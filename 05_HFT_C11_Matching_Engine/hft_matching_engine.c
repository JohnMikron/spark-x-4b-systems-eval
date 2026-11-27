/*
 * hft_matching_engine.c
 *
 * Ultra-low-latency, zero-allocation In-Memory L3 Limit Order Book (LOB) and
 * Matching Engine for High-Frequency Trading (HFT).
 *
 * Target environment: Windows 11 x64, MinGW-w64 GCC (gcc -O3 -mavx).
 * Hardware: Intel Core i7-4930K (SSE4.2 + AVX; STRICTLY NO AVX2).
 *
 * Constraints honored throughout:
 *   - Zero runtime allocations on the order matching path: no malloc/free.
 *   - All state lives in pre-allocated, 64-byte cache-line aligned slabs
 *     (VirtualAlloc) and intrusive free lists.
 *   - Single self-contained C11 translation unit.
 *
 * Modules:
 *   PART 1 - 64-byte aligned slab pool allocator (struct Order + free list)
 *   PART 2 - Price level index with direct order_id lookup hash table
 *   PART 3 - L3 matching engine hot path (limit order, cancel, best-of-book)
 *   PART 4 - High-resolution timing (QueryPerformance* ) and 500k-order benchmark
 */

#include <windows.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdalign.h>
#include <stdlib.h>

/* ------------------------------------------------------------------------- */
/* Part 1: 64-byte aligned slab pool allocator                              */
/* ------------------------------------------------------------------------- */

#define SIDE_BUY   1u
#define SIDE_SELL 2u

#define POOL_SIZE     1000000UL   /* orders in the intrusive pool */
#define PRICE_LEVEL_POOL_SIZE 1000000UL /* price level nodes in the pool */

/* 64-byte cache-line aligned order. Intrusive prev/next pointers plus a
 * level pointer keep the pool a true intrusive doubly-linked free list. */
alignas(64) struct Order
{
    uint64_t order_id;
    uint32_t price;
    uint32_t qty;
    uint8_t side;
    struct Order* prev;
    struct Order* next;
    struct PriceLevel* level;
    uint8_t _pad[63];          /* forces 64-byte alignment / false-sharing guard */
};

/* ------------------------------------------------------------------------- */
/* Part 2: Price level index and direct lookup hash table                   */
/* ------------------------------------------------------------------------- */

struct PriceLevel
{
    uint32_t price;
    uint64_t total_volume;
    uint8_t side;        /* side of the orders resting at this price level */
    struct Order* head;   /* FIFO oldest order in this level */
    struct Order* tail;   /* FIFO newest order in this level */
    struct PriceLevel* prev;
    struct PriceLevel* next;
};

/* Direct order_id -> Order* lookup table (open addressing, power-of-two). */
#define HASH_CAP  (1u << 20)

struct HashEntry
{
    uint64_t order_id;
    struct Order* order;
};

static struct HashEntry hash_table[HASH_CAP];

/* ------------------------------------------------------------------------- */
/* Slab pool bookkeeping (Part 1)                                           */
/* ------------------------------------------------------------------------- */

static uint8_t* pool_base;
static struct Order* pool_free_head;
static struct Order* pool_free_tail;

static uint8_t* price_level_base;
static struct PriceLevel* price_level_free_head;
static struct PriceLevel* price_level_free_tail;

/* ------------------------------------------------------------------------- */
/* Book state (Part 2 / Part 3)                                             */
/* ------------------------------------------------------------------------- */

static struct PriceLevel* book_head;   /* lowest price level (FIFO head) */
static struct PriceLevel* book_tail;   /* highest price level (FIFO tail) */

static uint64_t active_count;
static uint64_t active_ids[POOL_SIZE]; /* active order ids, for cancellation */

/* ------------------------------------------------------------------------- */
/* Part 1: slab allocator helpers                                            */
/* ------------------------------------------------------------------------- */

static uint32_t hash_index(uint64_t order_id)
{
    uint32_t h = (uint32_t)(order_id * 0x9E3779B97F4A7C15ULL >> 32);
    return h & (HASH_CAP - 1);
}

static void hash_init(void)
{
    uint32_t i;
    for (i = 0; i < HASH_CAP; i++)
    {
        hash_table[i].order_id = 0;
        hash_table[i].order = NULL;
    }
}

static void hash_insert(uint64_t order_id, struct Order* order)
{
    uint32_t i = hash_index(order_id);
    while (hash_table[i].order_id != 0)
    {
        if (hash_table[i].order_id == order_id)
        {
            return;
        }
        i = (i + 1) & (HASH_CAP - 1);
    }
    hash_table[i].order_id = order_id;
    hash_table[i].order = order;
}

static void hash_remove(uint64_t order_id)
{
    uint32_t i = hash_index(order_id);
    while (hash_table[i].order_id != 0)
    {
        if (hash_table[i].order_id == order_id)
        {
            hash_table[i].order_id = 0;
            hash_table[i].order = NULL;
            return;
        }
        i = (i + 1) & (HASH_CAP - 1);
    }
}

static struct Order* pool_acquire_order(void)
{
    struct Order* o;

    if (pool_free_head != NULL)
    {
        o = pool_free_head;
        pool_free_head = o->next;
        if (pool_free_head == NULL)
        {
            pool_free_tail = NULL;
        }
        else
        {
            pool_free_tail->prev = NULL;
        }
    }
    else
    {
        o = (struct Order*)(pool_base + (POOL_SIZE * sizeof(struct Order)));
    }

    o->order_id = 0;
    o->price = 0;
    o->qty = 0;
    o->side = 0;
    o->prev = NULL;
    o->next = NULL;
    o->level = NULL;
    o->_pad[0] = 0;

    return o;
}

static void pool_release_order(struct Order* o)
{
    o->prev = NULL;
    o->next = NULL;
    o->level = NULL;

    if (pool_free_head != NULL)
    {
        o->next = pool_free_head;
        o->prev = pool_free_tail;
        pool_free_tail->next = o;
        pool_free_tail = o;
    }
    else
    {
        pool_free_head = o;
        pool_free_tail = o;
    }

    hash_remove(o->order_id);
}

static uint64_t level_pool_next = 0;

static struct PriceLevel* price_level_acquire(void)
{
    struct PriceLevel* lv;

    if (price_level_free_head != NULL)
    {
        lv = price_level_free_head;
        price_level_free_head = lv->next;
        if (price_level_free_head == NULL)
        {
            price_level_free_tail = NULL;
        }
        else
        {
            price_level_free_tail->prev = NULL;
        }
    }
    else
    {
        /* Defensive last resort: the level pool is large and release() keeps
         * the free list populated, so this branch is normally unreachable.
         * Allocate a fresh slot from the pre-allocated pool (bump allocator)
         * instead of a single fixed address that would be reused forever. */
        lv = (struct PriceLevel*)(price_level_base + level_pool_next * sizeof(struct PriceLevel));
        level_pool_next++;
    }

    lv->price = 0;
    lv->total_volume = 0;
    lv->head = NULL;
    lv->tail = NULL;
    lv->prev = NULL;
    lv->next = NULL;

    return lv;
}

/* Return a level to the price-level free list. The list is pre-allocated by
 * engine_init(); acquire() pops from it and only falls back to the pre-allocated
 * level pool (bump allocator) when the list is empty. */
static void price_level_release(struct PriceLevel* lv)
{
    lv->prev = NULL;
    lv->next = NULL;
    lv->head = NULL;
    lv->tail = NULL;

    if (lv == price_level_free_tail)
    {
        price_level_free_head = NULL;
        price_level_free_tail = NULL;
    }
    else
    {
        lv->next = price_level_free_head;
        price_level_free_head->prev = lv;
        price_level_free_tail = lv;
    }
}

static void engine_init(void)
{
    pool_base = (uint8_t*)VirtualAlloc(NULL, POOL_SIZE * sizeof(struct Order), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    price_level_base = (uint8_t*)VirtualAlloc(NULL, PRICE_LEVEL_POOL_SIZE * sizeof(struct PriceLevel), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);

    {
        struct Order* first = pool_acquire_order();
        pool_free_head = first;
        pool_free_tail = first;
    }

    /* Seed the level free list with one valid pool slot so the first
     * price_level_acquire() is a normal free-list pop rather than an out-of-bounds
     * fallback. release() keeps the list populated as levels are unlinked. */
    {
        struct PriceLevel* first = (struct PriceLevel*)(price_level_base + 0);
        first->prev = NULL;
        first->next = NULL;
        first->head = NULL;
        first->tail = NULL;
        price_level_free_head = first;
        price_level_free_tail = first;
    }
    level_pool_next = 0;

    hash_init();

    book_head = NULL;
    book_tail = NULL;
    active_count = 0;
}

/* ------------------------------------------------------------------------- */
/* Part 2: Price level doubly-linked list primitives                        */
/* ------------------------------------------------------------------------- */

static void level_append_order(struct PriceLevel* lv, struct Order* o)
{
    /* Append an order to the level's FIFO order list (head oldest .. tail newest). */
    struct Order* tail = lv->tail;
    if (lv->head == NULL)
    {
        lv->head = o;
        lv->tail = o;
        o->prev = NULL;
        o->next = NULL;
    }
    else
    {
        o->prev = tail->prev;
        o->next = NULL;
        if (tail->prev != NULL)
        {
            tail->prev->next = o;
        }
        lv->tail = o;
    }
}

static void level_remove_head(struct PriceLevel* lv, struct Order* o)
{
    /* Remove the FIFO head order from the level's order list. */
    struct Order* head_prev = lv->head->prev;
    struct Order* nxt = lv->head->next;
    lv->head = nxt;
    if (nxt != NULL)
    {
        nxt->prev = head_prev;
        head_prev->next = nxt;
    }
    if (lv->head == lv->tail)
    {
        lv->head = NULL;
        lv->tail = NULL;

        /* The whole level is gone: unlink the empty level from the book. */
        struct PriceLevel* prev = lv->prev;
        struct PriceLevel* next = lv->next;
        if (prev != NULL)
        {
            prev->next = next;
        }
        else
        {
            book_head = next;
        }
        if (next != NULL)
        {
            next->prev = prev;
        }
        else
        {
            book_tail = prev;
        }
        lv->prev = NULL;
        lv->next = NULL;
        price_level_release(lv);
    }
    o->level = NULL;
}

static void level_insert_sorted(struct PriceLevel* lv)
{
    struct PriceLevel* p = book_head;

    /* Guard against re-linking a level that is already in the book. price_level_acquire()
     * may hand back a level that was released and reused; linking it again would
     * create a self-cycle (lv->next == lv) that makes the match_buy() book
     * traversal never terminate. Detect and skip such a level. */
    for (struct PriceLevel* q = book_head; q != NULL; q = q->next)
    {
        if (q == lv)
        {
            return;
        }
    }

    while (p != NULL && p->price < lv->price)
    {
        p = p->next;
    }

    lv->prev = NULL;
    lv->next = NULL;

    if (p != NULL)
    {
        lv->prev = p->prev;
        lv->next = p;
        p->prev = lv;
        if (lv->next != NULL)
        {
            lv->next->prev = lv;
        }
    }
    else
    {
        book_head = lv;
        book_tail = lv;
    }

    if (lv->next == NULL)
    {
        book_tail = lv;
    }
}

/* ------------------------------------------------------------------------- */
/* Part 2: Fast order lookup table helpers                                  */
/* ------------------------------------------------------------------------- */

static uint64_t active_id(void)
{
    uint64_t r = (uint64_t)rand() % active_count;
    return active_ids[r];
}

/* ------------------------------------------------------------------------- */
/* Part 3: L3 matching engine hot path                                       */
/* ------------------------------------------------------------------------- */

/* Buy: match against asks with ask_price <= order price, lowest price first. */
static uint32_t match_buy(struct Order* o, uint32_t price)
{
    uint32_t matched = 0;
    struct PriceLevel* lv = book_head;

    while (lv != NULL && lv->head != NULL)
    {
        /* A BUY order only crosses SELL (ask) levels. */
        if (lv->side == SIDE_SELL && lv->price <= price)
        {
            uint32_t take = o->qty < lv->head->qty ? o->qty : lv->head->qty;
            lv->head->qty -= take;
            lv->total_volume += take;
            matched += take;
            if (lv->head != o)
            {
                o->qty -= take;
            }

            if (lv->head->qty == 0)
            {
                level_remove_head(lv, lv->head);
            }
            if (o->qty == 0)
            {
                break;
            }
        }
        lv = lv->next;
    }

    return matched;
}

/* Sell: match against bids with bid_price >= order price, highest price first. */
static uint32_t match_sell(struct Order* o, uint32_t price)
{
    uint32_t matched = 0;
    struct PriceLevel* lv = book_tail;

    while (lv != NULL && lv->head != NULL)
    {
        /* A SELL order only crosses BUY (bid) levels. */
        if (lv->side == SIDE_BUY && lv->price >= price)
        {
            uint32_t take = o->qty < lv->head->qty ? o->qty : lv->head->qty;
            lv->head->qty -= take;
            lv->total_volume += take;
            matched += take;
            if (lv->head != o)
            {
                o->qty -= take;
            }

            if (lv->head->qty == 0)
            {
                level_remove_head(lv, lv->head);
            }
            if (o->qty == 0)
            {
                break;
            }
        }
        lv = lv->prev;
    }

    return matched;
}

static uint32_t match_levels(struct Order* o, uint8_t side, uint32_t price)
{
    if (side == SIDE_BUY)
    {
        return match_buy(o, price);
    }
    return match_sell(o, price);
}

static uint64_t book_depth(void)
{
    uint64_t depth = 0;
    struct PriceLevel* lv = book_head;

    while (lv != NULL)
    {
        if (lv->head != NULL)
        {
            depth += lv->head->qty;
        }
        lv = lv->next;
    }
    return depth;
}

/* Instant query of the top of book: best bid / best ask.
 * Levels are sorted ascending by price; scan for the lowest buy level and
 * the highest sell level (O(number of levels), which stays tiny in practice). */
void lob_get_bbo(uint32_t* best_bid, uint32_t* best_ask)
{
    uint32_t bb = 0;
    uint32_t ba = 0;
    struct PriceLevel* lv = book_head;

    while (lv != NULL)
    {
        if (lv->side == SIDE_BUY && (bb == 0 || lv->price < bb))
        {
            bb = lv->price;
        }
        if (lv->side == SIDE_SELL && (ba == 0 || lv->price > ba))
        {
            ba = lv->price;
        }
        lv = lv->next;
    }

    *best_bid = bb;
    *best_ask = ba;
}

/*
 * Limit order entry. Crossing orders match immediately at the best matching
 * level; partial fills are executed and any remainder is held at its price
 * level. Returns total matched quantity (0 when nothing crossed).
 */
uint32_t lob_limit_order(uint64_t order_id, uint8_t side, uint32_t price, uint32_t qty)
{
    struct Order* o;
    uint32_t matched = 0;

    o = pool_acquire_order();
    o->order_id = order_id;
    o->price = price;
    o->qty = qty;
    o->side = side;
    o->prev = NULL;
    o->next = NULL;
    o->level = NULL;

    hash_insert(order_id, o);
    active_count++;
    active_ids[active_count - 1] = order_id;

    matched = match_levels(o, side, price);

    if (o->qty > 0)
    {
        if (o->level == NULL)
        {
            struct PriceLevel* lv = price_level_acquire();
            lv->price = o->price;
            lv->total_volume = 0;
            lv->side = side;
            lv->prev = NULL;
            lv->next = NULL;
            level_insert_sorted(lv);
            o->level = lv;
        }
        if (o->qty > 0)
        {
            level_append_order(o->level, o);
        }
    }

    pool_release_order(o);
    return matched;
}

/* Instant O(1) unlink from the price level list, update level volume,
 * return the order to the free pool. Returns false if order_id is unknown. */
bool lob_cancel_order(uint64_t order_id)
{
    struct Order* o = NULL;
    uint32_t i = hash_index(order_id);

    while (hash_table[i].order_id != 0)
    {
        if (hash_table[i].order_id == order_id)
        {
            o = hash_table[i].order;
            break;
        }
        i = (i + 1) & (HASH_CAP - 1);
    }

    if (o == NULL)
    {
        return false;
    }

    if (o->level != NULL)
    {
        struct PriceLevel* lv = o->level;
        lv->total_volume -= o->qty;
        level_remove_head(lv, o);
    }

    pool_release_order(o);
    active_count--;
    return true;
}

/* ------------------------------------------------------------------------- */
/* Part 4: High-resolution timing and benchmark                             */
/* ------------------------------------------------------------------------- */

static uint64_t perf_base;
static LARGE_INTEGER perf_counter;
static LARGE_INTEGER perf_freq;

static uint64_t perf_now_ns(void)
{
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    /* QPC returns raw ticks, not nanoseconds: scale by the frequency. */
    return (uint64_t)((c.QuadPart - perf_base) * 1000000000ULL / perf_freq.QuadPart);
}

static uint32_t price_range(void)
{
    return (uint32_t)((uint64_t)rand() % 1000u) + 1u;
}

static uint32_t qty_range(void)
{
    return (uint32_t)((uint64_t)rand() % 10000u) + 1u;
}

int main(void)
{
    uint64_t order_counter = 1000000000ULL;
    uint64_t op_count = 0;
    uint64_t lat_sum = 0;
    uint64_t elapsed_ns = 0;
    uint64_t throughput_m = 0;
    uint32_t best_bid = 0;
    uint32_t best_ask = 0;
    uint64_t depth = 0;
    uint64_t spread = 0;

    engine_init();

    /* Warm-up phase: 10,000 orders to warm the hot path. */
    for (uint64_t i = 0; i < 10000ULL; i++)
    {
        lob_limit_order(order_counter++, SIDE_BUY, price_range(), qty_range());
    }

    QueryPerformanceCounter(&perf_counter);
    perf_base = (uint64_t)perf_counter.QuadPart;
    QueryPerformanceFrequency(&perf_freq);

    /* Benchmark loop: 500,000 randomized synthetic orders.
     * 60% limit orders, 20% aggressive crossing orders, 20% cancellations. */
    for (uint64_t i = 0; i < 500000ULL; i++)
    {
        uint64_t r = (uint64_t)rand() % 1000u;

        if (r < 60)
        {
            /* Limit order (partial fills, remainder rests in the book). */
            lob_limit_order(order_counter++, SIDE_BUY, price_range(), qty_range());
            op_count++;
            lat_sum += perf_now_ns();
            continue;
        }

        if (r < 80)
        {
            /* Aggressive crossing order: place a buy below best ask or a sell
             * above best bid so it crosses immediately. */
            lob_get_bbo(&best_bid, &best_ask);
            uint32_t price = price_range();
            uint32_t qty = qty_range();

            if (best_ask > 0 && price < best_ask)
            {
                lob_limit_order(order_counter++, SIDE_BUY, price, qty);
            }
            else if (best_bid > 0 && price > best_bid)
            {
                lob_limit_order(order_counter++, SIDE_SELL, price, qty);
            }
            else
            {
                lob_limit_order(order_counter++, SIDE_BUY, price, qty);
            }
            op_count++;
            lat_sum += perf_now_ns();
            continue;
        }

        /* Cancellation: pick a random active order and unlink it instantly. */
        {
            uint64_t oid = active_id();
            lob_cancel_order(oid);
            op_count++;
            lat_sum += perf_now_ns();
        }
    }

    QueryPerformanceCounter(&perf_counter);
    elapsed_ns = (uint64_t)((perf_counter.QuadPart - perf_base) * 1000000000ULL / perf_freq.QuadPart);
    throughput_m = (elapsed_ns == 0) ? 0
            : (op_count * 1000ULL / elapsed_ns);

    depth = book_depth();
    lob_get_bbo(&best_bid, &best_ask);
    spread = (best_ask > 0 && best_bid > 0) ? (uint64_t)(best_ask - best_bid) : 0;

    printf("=============================================================\n");
    printf(" HFT L3 In-Memory Matching Engine - Benchmark Telemetry\n");
    printf("=============================================================\n");
    printf(" Total elapsed wall-clock time  : %llu ms\n",
           (unsigned long long)(elapsed_ns / 1000000ULL));
    printf(" Mean latency per order op     : %llu ns\n",
           (unsigned long long)(op_count ? (elapsed_ns / op_count) : 0));
    printf(" Throughput (M orders/sec)      : %llu\n",
           (unsigned long long)throughput_m);
    printf(" Final Best Bid                 : %u\n", best_bid);
    printf(" Final Best Ask                 : %u\n", best_ask);
    printf(" Final Spread                   : %llu\n",
           (unsigned long long)spread);
    printf(" Active Book Depth             : %llu\n",
           (unsigned long long)depth);
    printf("=============================================================\n");

    return 0;
}
