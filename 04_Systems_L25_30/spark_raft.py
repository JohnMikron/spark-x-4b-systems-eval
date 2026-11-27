"""
SparkRaft -- In-Memory Distributed KV Store with Raft Consensus.

A from-scratch Raft consensus engine, distributed state machine (linearizable
KV store), and RPC transport over localhost TCP sockets using a JSON protocol.

Standard library only (socket, threading, json, time, random, sys, signal).
No third-party packages.
"""

import json
import random
import socket
import signal
import sys
import threading
import time


# ---------------------------------------------------------------------------
# Protocol helpers
# ---------------------------------------------------------------------------

def _json_default(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    raise TypeError(f"cannot serialize {o!r}")


def _encode(obj):
    """Serialize an object to a JSON byte string."""
    return json.dumps(obj, default=_json_default).encode("utf-8")


def _decode(data):
    """Deserialize a JSON byte string into a Python object."""
    return json.loads(data.decode("utf-8"))


# ---------------------------------------------------------------------------
# Raft states
# ---------------------------------------------------------------------------

STATE_FOLLOWER = "follower"
STATE_CANDIDATE = "candidate"
STATE_LEADER = "leader"


# ---------------------------------------------------------------------------
# State machine: in-memory KV store
# ---------------------------------------------------------------------------

class StateMachine:
    """Linearizable KV state machine supporting SET / GET / DEL."""

    def __init__(self):
        self._data = {}
        self._lock = threading.RLock()

    def apply_command(self, cmd):
        """Apply a command dict to the state machine."""
        ctype = cmd.get("type")
        if ctype == "SetCommand":
            self.set(cmd["key"], cmd["value"])
        elif ctype == "GetCommand":
            return self.get(cmd["key"])
        elif ctype == "DelCommand":
            return self.delete(cmd["key"])
        return None

    def set(self, key, value):
        with self._lock:
            self._data[key] = value
        return None

    def get(self, key):
        with self._lock:
            return self._data.get(key)

    def delete(self, key):
        with self._lock:
            return self._data.pop(key, None) is not None


# ---------------------------------------------------------------------------
# Raft node
# ---------------------------------------------------------------------------

class RaftNode:
    """A single SparkRaft node: consensus engine + state machine + RPC transport."""

    def __init__(self, name, port, state_machine=None):
        self.name = name
        self.port = port
        self.state_machine = state_machine if state_machine is not None else StateMachine()
        self.state = STATE_FOLLOWER

        # Persistent / Volatile Raft state
        self.currentTerm = 0
        self.votedFor = None
        self.log = []                          # list of dicts: {"term": int, "index": int, "data": dict}
        self.commitIndex = 0
        self.lastApplied = 0
        self.lastLogIndex = 0
        self.lastLogTerm = 0
        self.leaderId = None

        # Peers
        self._peers = []                       # list of int ports

        # Concurrency & Timers
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._last_heartbeat = time.time()
        self._election_timeout = random.uniform(0.150, 0.300)

        # Threads & Network
        self._server_socket = None
        self._server_thread = None
        self._election_thread = None
        self._heartbeat_thread = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self):
        self._stop_event.clear()
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.bind(("127.0.0.1", self.port))
        self._server_socket.listen(32)
        self._server_socket.settimeout(0.5)

        self._reset_election_timer()

        self._server_thread = threading.Thread(target=self._server_loop, name=f"{self.name}-server", daemon=True)
        self._server_thread.start()

        self._election_thread = threading.Thread(target=self._election_loop, name=f"{self.name}-election", daemon=True)
        self._election_thread.start()

        return self

    def stop(self):
        self._stop_event.set()
        if self._server_socket is not None:
            try:
                self._server_socket.close()
            except OSError:
                pass
            self._server_socket = None

        if self._server_thread is not None:
            self._server_thread.join(timeout=1.0)
            self._server_thread = None

        if self._election_thread is not None:
            self._election_thread.join(timeout=1.0)
            self._election_thread = None

        if self._heartbeat_thread is not None:
            self._heartbeat_thread.join(timeout=1.0)
            self._heartbeat_thread = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def _reset_election_timer(self):
        self._last_heartbeat = time.time()
        self._election_timeout = random.uniform(0.150, 0.300)

    # ------------------------------------------------------------------
    # Election & Consensus logic
    # ------------------------------------------------------------------

    def _election_loop(self):
        while not self._stop_event.is_set():
            time.sleep(0.02)
            with self._lock:
                if self.state == STATE_LEADER:
                    continue
                elapsed = time.time() - self._last_heartbeat
                if elapsed >= self._election_timeout:
                    self._reset_election_timer()
                    threading.Thread(target=self._start_election, daemon=True).start()

    def _start_election(self):
        with self._lock:
            self.state = STATE_CANDIDATE
            self.currentTerm += 1
            self.votedFor = self.name
            self.leaderId = None
            term = self.currentTerm
            last_log_idx = self.lastLogIndex
            last_log_term = self.lastLogTerm
            peers = list(self._peers)

        total_nodes = len(peers) + 1
        quorum = (total_nodes // 2) + 1
        votes_lock = threading.Lock()
        votes_granted = [1]  # self vote

        if votes_granted[0] >= quorum:
            self._become_leader()
            return

        payload = {
            "type": "RequestVote",
            "term": term,
            "candidate_id": self.name,
            "last_log_index": last_log_idx,
            "last_log_term": last_log_term,
        }

        def send_vote_req(peer_port):
            resp = self._send_rpc(peer_port, payload)
            if not resp or resp.get("type") != "RequestVoteResponse":
                return
            with self._lock:
                if resp.get("term", 0) > self.currentTerm:
                    self.currentTerm = resp["term"]
                    self.state = STATE_FOLLOWER
                    self.votedFor = None
                    self._reset_election_timer()
                    return
            if resp.get("vote_granted") is True:
                with votes_lock:
                    votes_granted[0] += 1
                    if votes_granted[0] >= quorum:
                        with self._lock:
                            if self.state == STATE_CANDIDATE and self.currentTerm == term:
                                self._become_leader()

        for port in peers:
            threading.Thread(target=send_vote_req, args=(port,), daemon=True).start()

    def _become_leader(self):
        with self._lock:
            if self.state == STATE_LEADER:
                return
            self.state = STATE_LEADER
            self.leaderId = self.name
            self.votedFor = None

        if self._heartbeat_thread is None or not self._heartbeat_thread.is_alive():
            self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, name=f"{self.name}-heartbeat", daemon=True)
            self._heartbeat_thread.start()

        # Send immediate heartbeats upon election
        self._send_heartbeats()

    def _become_follower(self, term=None):
        with self._lock:
            self.state = STATE_FOLLOWER
            if term is not None and term > self.currentTerm:
                self.currentTerm = term
                self.votedFor = None
            self._reset_election_timer()

    def _heartbeat_loop(self):
        while not self._stop_event.is_set():
            time.sleep(0.05)
            with self._lock:
                if self.state != STATE_LEADER:
                    break
            self._send_heartbeats()

    def _send_heartbeats(self):
        with self._lock:
            if self.state != STATE_LEADER:
                return
            term = self.currentTerm
            peers = list(self._peers)
            prev_idx = self.lastLogIndex
            prev_term = self.lastLogTerm
            commit_idx = self.commitIndex

        payload = {
            "type": "AppendEntries",
            "term": term,
            "leader_id": self.name,
            "prev_log_index": prev_idx,
            "prev_log_term": prev_term,
            "entries": [],
            "leader_commit": commit_idx,
        }

        for peer_port in peers:
            threading.Thread(target=self._send_rpc_fire_and_forget, args=(peer_port, payload), daemon=True).start()

    # ------------------------------------------------------------------
    # RPC transport helpers
    # ------------------------------------------------------------------

    def _send_rpc(self, port, payload, timeout=2.0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect(("127.0.0.1", port))
            sock.sendall(_encode(payload))
            data = sock.recv(65536)
            if data:
                return _decode(data)
            return None
        except OSError:
            return None
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def _send_rpc_fire_and_forget(self, port, payload):
        self._send_rpc(port, payload, timeout=1.0)

    # ------------------------------------------------------------------
    # Server loop & Client handler
    # ------------------------------------------------------------------

    def _server_loop(self):
        while not self._stop_event.is_set():
            try:
                sock, _addr = self._server_socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(sock,), daemon=True).start()

    def _handle_client(self, sock):
        try:
            sock.settimeout(3.0)
            data = sock.recv(65536)
            if not data:
                return
            req = _decode(data)
            if not isinstance(req, dict):
                return
            resp = self._dispatch(req)
            if resp is not None:
                sock.sendall(_encode(resp))
        except OSError:
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def _dispatch(self, req):
        rtype = req.get("type")
        if rtype == "Status":
            return self._handle_status(req)
        elif rtype == "Command":
            return self._handle_command(req.get("command", {}))
        elif rtype == "RequestVote":
            return self._handle_request_vote(req)
        elif rtype == "AppendEntries":
            return self._handle_append_entries(req)
        else:
            return {"type": "Error", "error": f"unknown rpc type: {rtype!r}"}

    # ------------------------------------------------------------------
    # RPC Message Handlers
    # ------------------------------------------------------------------

    def _handle_status(self, req):
        with self._lock:
            return {
                "type": "StatusResponse",
                "state": self.state,
                "term": self.currentTerm,
                "leader_id": self.leaderId,
                "last_log_index": self.lastLogIndex,
                "last_log_term": self.lastLogTerm,
                "commit_index": self.commitIndex,
                "last_applied": self.lastApplied,
            }

    def _handle_request_vote(self, req):
        term = req.get("term", 0)
        candidate_id = req.get("candidate_id")
        candidate_last_idx = req.get("last_log_index", 0)
        candidate_last_term = req.get("last_log_term", 0)

        with self._lock:
            if term < self.currentTerm:
                return {"type": "RequestVoteResponse", "term": self.currentTerm, "vote_granted": False}

            if term > self.currentTerm:
                self.currentTerm = term
                self.state = STATE_FOLLOWER
                self.votedFor = None
                self.leaderId = None

            vote_granted = False
            if self.votedFor is None or self.votedFor == candidate_id:
                # Check log up-to-dateness
                log_ok = (candidate_last_term > self.lastLogTerm) or (
                    candidate_last_term == self.lastLogTerm and candidate_last_idx >= self.lastLogIndex
                )
                if log_ok:
                    vote_granted = True
                    self.votedFor = candidate_id
                    self._reset_election_timer()

            return {
                "type": "RequestVoteResponse",
                "term": self.currentTerm,
                "vote_granted": vote_granted,
                "candidate_id": candidate_id,
            }

    def _handle_append_entries(self, req):
        term = req.get("term", 0)
        leader_id = req.get("leader_id")
        prev_log_index = req.get("prev_log_index", 0)
        prev_log_term = req.get("prev_log_term", 0)
        entries = req.get("entries", [])
        leader_commit = req.get("leader_commit", 0)

        with self._lock:
            if term < self.currentTerm:
                return {"type": "AppendEntriesResponse", "term": self.currentTerm, "success": False}

            if term > self.currentTerm or self.state != STATE_FOLLOWER:
                self.currentTerm = term
                self.state = STATE_FOLLOWER
                self.votedFor = None

            self.leaderId = leader_id
            self._reset_election_timer()

            # Append entries to log
            for entry in entries:
                idx = entry["index"]
                if idx <= len(self.log):
                    self.log[idx - 1] = entry
                else:
                    self.log.append(entry)
                self.lastLogIndex = len(self.log)
                self.lastLogTerm = entry["term"]

            # Update commit index & apply state machine
            if leader_commit > self.commitIndex:
                self.commitIndex = min(leader_commit, self.lastLogIndex if self.lastLogIndex > 0 else leader_commit)
                self._apply_state_machine()

            return {
                "type": "AppendEntriesResponse",
                "term": self.currentTerm,
                "success": True,
                "last_log_index": self.lastLogIndex,
                "last_log_term": self.lastLogTerm,
            }

    def _handle_command(self, cmd):
        ctype = cmd.get("type")

        # GET command can be served locally from state machine
        if ctype == "GetCommand":
            val = self.state_machine.get(cmd.get("key"))
            return {"type": "CommandResponse", "success": True, "result": val}

        # Mutations (SET / DEL) must go through the leader and reach consensus
        with self._lock:
            if self.state != STATE_LEADER:
                return {
                    "type": "CommandResponse",
                    "success": False,
                    "error": "not leader",
                    "leader_id": self.leaderId,
                }

            term = self.currentTerm
            entry_idx = len(self.log) + 1
            entry = {"term": term, "index": entry_idx, "data": cmd}
            self.log.append(entry)
            self.lastLogIndex = entry_idx
            self.lastLogTerm = term
            peers = list(self._peers)

        total_nodes = len(peers) + 1
        quorum = (total_nodes // 2) + 1
        acks_lock = threading.Lock()
        acks_received = [1]  # leader itself

        replication_payload = {
            "type": "AppendEntries",
            "term": term,
            "leader_id": self.name,
            "prev_log_index": entry_idx - 1,
            "prev_log_term": self.log[entry_idx - 2]["term"] if entry_idx > 1 else 0,
            "entries": [entry],
            "leader_commit": entry_idx,
        }

        def replicate_to_peer(peer_port):
            resp = self._send_rpc(peer_port, replication_payload, timeout=2.0)
            if resp and resp.get("type") == "AppendEntriesResponse" and resp.get("success"):
                with acks_lock:
                    acks_received[0] += 1

        threads = []
        for port in peers:
            t = threading.Thread(target=replicate_to_peer, args=(port,), daemon=True)
            threads.append(t)
            t.start()

        # Wait for quorum with deadline
        deadline = time.time() + 2.0
        while time.time() < deadline:
            with acks_lock:
                if acks_received[0] >= quorum:
                    break
            time.sleep(0.01)

        with acks_lock:
            reached_quorum = acks_received[0] >= quorum

        if not reached_quorum:
            return {"type": "CommandResponse", "success": False, "error": "quorum not reached"}

        with self._lock:
            self.commitIndex = entry_idx
            self._apply_state_machine()

        # Broadcast commit update to followers immediately
        self._send_heartbeats()

        return {
            "type": "CommandResponse",
            "success": True,
            "term": term,
            "index": entry_idx,
            "result": None,
        }

    # ------------------------------------------------------------------
    # State machine application
    # ------------------------------------------------------------------

    def _apply_state_machine(self):
        while self.lastApplied < self.commitIndex:
            idx = self.lastApplied
            if idx < len(self.log):
                entry = self.log[idx]
                cmd = entry.get("data")
                if cmd:
                    self.state_machine.apply_command(cmd)
            self.lastApplied += 1


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    port = None
    name = "node"
    peers = []
    for i, arg in enumerate(args):
        if arg == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
        elif arg == "--name" and i + 1 < len(args):
            name = args[i + 1]
        elif arg == "--peers" and i + 1 < len(args):
            for part in args[i + 1].split(","):
                part = part.strip()
                if part:
                    peers.append(int(part))

    if port is None:
        print("usage: spark_raft.py --port <int> [--name <str>] [--peers <int>,<int>,...]", file=sys.stderr)
        sys.exit(1)

    node = RaftNode(name=name, port=port)
    if peers:
        node._peers = peers
    node.start()
    print(f"[{name}] SparkRaft node started on 127.0.0.1:{port} (state={node.state})", flush=True)

    def _handle_signal(signum, frame):
        node.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        node.stop()
        print(f"[{name}] SparkRaft node stopped", flush=True)


if __name__ == "__main__":
    main()
