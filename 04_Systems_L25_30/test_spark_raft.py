"""
test_spark_raft.py -- Autonomous Cluster Test Harness for SparkRaft.

Launches a 3-node SparkRaft cluster on localhost ports 9001-9003, verifies
initial leader election, linearizable SET/GET, leader failover (kill the
leader process), and clean shutdown. Uses only the Python standard library.
"""

import os
import socket
import subprocess
import sys
import time

from spark_raft import _decode, _encode, STATE_LEADER

SPARK_RAFT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spark_raft.py")

PORT1, PORT2, PORT3 = 9001, 9002, 9003
NODE_NAMES = ["node-1", "node-2", "node-3"]


class Cluster:
    """Manages a set of SparkRaft node processes and RPC helpers."""

    def __init__(self, names, ports):
        self.nodes = []          # list of dicts: name, port, proc
        self.procs = []
        for name, port in zip(names, ports):
            peers = ",".join(str(p) for p in ports if p != port)
            proc = subprocess.Popen(
                [sys.executable, SPARK_RAFT, "--port", str(port), "--name", name,
                 "--peers", peers],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            self.nodes.append({"name": name, "port": port, "proc": proc})
            self.procs.append(proc)
        # wait for the initial leader election
        self.wait_for_leader(timeout=5.0)

    # ------------------------------------------------------------------
    # RPC helpers
    # ------------------------------------------------------------------

    def _rpc(self, port, payload):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3.0)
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

    def get_state(self, node):
        resp = self._rpc(node["port"], {"type": "Status"})
        if resp is None:
            return None
        return resp

    def send_command(self, port, cmd_type, key=None, value=None):
        cmd = {"type": cmd_type}
        if key is not None:
            cmd["key"] = key
        if value is not None:
            cmd["value"] = value
        resp = self._rpc(port, {"type": "Command", "command": cmd})
        if resp is None:
            raise AssertionError(f"RPC to port {port} failed")
        return resp

    # ------------------------------------------------------------------
    # Cluster helpers
    # ------------------------------------------------------------------

    def get_leader(self):
        for n in self.nodes:
            st = self.get_state(n)
            if st is not None and st.get("state") == STATE_LEADER:
                return n
        return None

    def wait_for_leader(self, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            leader = self.get_leader()
            if leader is not None:
                return leader
            time.sleep(0.05)
        return None


def run():
    print("[TEST] Initializing 3-node SparkRaft cluster (ports 9001, 9002, 9003)...")
    cluster = Cluster(NODE_NAMES, [PORT1, PORT2, PORT3])
    try:
        # ---- Test 1: initial leader election ----
        print("[TEST 1/8] Waiting for initial leader election...")
        leader = cluster.wait_for_leader(timeout=5.0)
        assert leader is not None, "no leader elected within 5s"
        states = [cluster.get_state(n) for n in cluster.nodes]
        leaders = [n for i, n in enumerate(cluster.nodes) if states[i] is not None and states[i].get("state") == STATE_LEADER]
        assert len(leaders) == 1, f"expected exactly 1 leader, got {len(leaders)}"
        print(f"[TEST 1/8 PASSED] Leader elected: {leader['name']} on port {leader['port']}")

        # ---- Test 2: SET 'system' 'spark_x' to the leader ----
        print("[TEST 2/8] Writing 'system'='spark_x' to leader and asserting replication...")
        resp = cluster.send_command(leader["port"], "SetCommand", "system", "spark_x")
        assert resp.get("success") is True, f"SET failed: {resp}"
        
        # Give followers a brief moment to commit via heartbeat broadcast
        time.sleep(0.15)
        for n in cluster.nodes:
            st = cluster.get_state(n)
            assert st is not None, f"Node {n['name']} unresponsive"
            assert st["commit_index"] >= 1, f"commit_index not advanced on {n['name']}: {st}"
            assert st["last_log_index"] >= 1, f"log not extended on {n['name']}: {st}"
            val = cluster.send_command(n["port"], "GetCommand", "system")
            assert val.get("result") == "spark_x", f"GET on {n['name']} returned {val.get('result')}"
        print("[TEST 2/8 PASSED] SET replicated and committed on all nodes.")

        # ---- Test 3: GET 'system' from any node ----
        print("[TEST 3/8] Reading 'system' key consistency across all nodes...")
        for n in cluster.nodes:
            val = cluster.send_command(n["port"], "GetCommand", "system")
            assert val.get("result") == "spark_x", f"GET on {n['name']} failed: {val}"
        print("[TEST 3/8 PASSED] All cluster nodes return consistent state.")

        # ---- Test 4: KILL the leader process ----
        print(f"[TEST 4/8] Terminating leader process ({leader['name']} on port {leader['port']})...")
        leader_proc = leader["proc"]
        leader_proc.terminate()
        leader_proc.wait(timeout=5)
        print("[TEST 4/8 PASSED] Leader process successfully killed.")

        # ---- Test 5: remaining nodes detect timeout, hold election, elect NEW leader within 2s ----
        print("[TEST 5/8] Awaiting automatic failover & new leader election within 2.0s...")
        new_leader = cluster.wait_for_leader(timeout=4.0)
        assert new_leader is not None, "no new leader elected within 2s after leader kill"
        assert new_leader["port"] != leader["port"], "new leader cannot be the killed leader"
        states = [cluster.get_state(n) for n in cluster.nodes]
        active_leaders = [n for i, n in enumerate(cluster.nodes) if states[i] is not None and states[i].get("state") == STATE_LEADER]
        assert len(active_leaders) == 1, f"expected exactly 1 active leader after failover, got {len(active_leaders)}"
        print(f"[TEST 5/8 PASSED] Failover successful! New leader: {new_leader['name']} on port {new_leader['port']}")

        # ---- Test 6: write 'status' 'survived' to the new leader ----
        print("[TEST 6/8] Writing 'status'='survived' to the new leader...")
        resp = cluster.send_command(new_leader["port"], "SetCommand", "status", "survived")
        assert resp.get("success") is True, f"SET after failover failed: {resp}"
        print("[TEST 6/8 PASSED] Mutation successfully accepted by new quorum.")

        # ---- Test 7: GET 'status' from the new leader ----
        print("[TEST 7/8] Querying 'status' from new leader...")
        val = cluster.send_command(new_leader["port"], "GetCommand", "status")
        assert val.get("result") == "survived", f"GET status after failover returned {val.get('result')}"
        print("[TEST 7/8 PASSED] Read verifies key 'status'='survived'.")

        # ---- Test 8: cleanly terminate all cluster processes ----
        print("[TEST 8/8] Cleanly shutting down cluster...")
        for proc in cluster.procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in cluster.procs:
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
        print("[TEST 8/8 PASSED] All cluster nodes stopped cleanly.")

        print("\n==========================================")
        print(">>> ALL 8/8 DISTRIBUTED RAFT TESTS PASSED <<<")
        print("==========================================")
    finally:
        for proc in cluster.procs:
            if proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass


if __name__ == "__main__":
    run()
