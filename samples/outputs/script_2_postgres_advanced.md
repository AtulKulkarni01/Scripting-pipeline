# Indexing in PostgreSQL


---
## Opening  ·  5 min

Alright — let's start with a feeling everyone in this room probably knows: you write a perfectly nice SQL query. Maybe something like:

    SELECT * FROM users WHERE email = 'student@scaler.com';

You run it. It works, no error, all good... and then, as your table grows, that same query suddenly takes seconds. Or worse: your dashboard times out, your website gets slow, your boss asks you why analytics data is lagging. 

Here's the kicker — the query was always simple, the table just got bigger. Why does that happen? And more importantly, what can we do about it?

Now, a quick callback for those who joined last session: we know how SELECT and WHERE work, right? They're like asking your friend, “Hey, find me the notebook with my name on the cover.” But imagine your friend has to open every single notebook to check — that's what a database does if it has no smarter way. It flips through every row: fast if there are ten notebooks, slow if there are a million. 

For those further along: yes, this is the classic table scan, and yes, Postgres isn't reading files line by line, but under the hood, it's still checking every page for a match — that's where the pain starts, and that's where indexes come in. 

But here's the trap: adding an index isn't always a free win. Sometimes, the cure causes its own headaches — slower writes, bigger storage, even queries that skip your shiny new index. Our job today is to figure out not just how to use indexes, but *when* they're actually helping, when they're hurting, and how Postgres is making decisions behind the scenes.

So, here's the plan:
- First, we'll see exactly when and why queries get slow, even with simple WHERE clauses.
- Then, we'll pop the hood on the most common index type in Postgres — the B-tree — to see how it actually works, and why it's everywhere.
- After that, we'll get hands-on with query plans, learning to read and diagnose why Postgres sometimes skips our indexes.
- And finally, we'll look at the dark side: when indexes become a liability, not a solution.

By the end, you'll have a mental model — not just button-click knowledge — about how Postgres thinks about your queries.

Let's dive in by feeling the pain for ourselves: we'll run some basic queries and see, live, how a seemingly-simple SELECT can turn into a performance bottleneck as our data grows.


---
## Why queries get slow  ·  15 min

Alright, everyone — let’s start with a scenario almost everyone here has felt, whether you’re just starting out or you’ve been wrestling with Postgres for years. You write a simple-looking SELECT query, a nice short WHERE clause... and it just crawls. Maybe it even freezes your app. 

Question is: Why? SQL looks so declarative — almost like English! Surely the database knows how to find the answer quickly, right? Well, not always.

Let’s make this real. Imagine you’re running a simple e-commerce app. You want to find all orders for a specific customer. Totally standard, right? But as your data grows — thousands, then millions of orders — suddenly, your query times jump from milliseconds to seconds. We’re going to see exactly why that happens, and what’s going on under the covers.

# ACTION: Let's switch to our Postgres console. 
# Let's see what happens when we have a table with a lot of rows.

-- We've already got a table called orders. Let's make sure it's big enough to notice slowdowns.
INSERT INTO orders (customer_id, amount, status)
SELECT (random()*1000)::int, (random()*500)::numeric(10,2), 'COMPLETE'
FROM generate_series(1, 500000);

-- That just added half a million rows. Now let's try a simple query:
SELECT * FROM orders WHERE customer_id = 42;

Let’s watch what happens here. For some of you, that query just took a few seconds. Or maybe more, depending on your laptop. Anyone surprised? 

Here’s the thing: Postgres isn’t being lazy — it’s doing exactly what it’s told. But unless we help it out, it has to scan every single row in the table, looking for customer_id = 42. That’s called a full table scan or a sequential scan — literally: pick up each row, check if it matches, repeat 500,000 times.

For those new to this: yes, it really does check every row. There’s no magic look-up by value — not until we add it, anyway. For the folks with experience here: you already know what’s coming next, but stick with me — the internals matter for the trade-offs we’ll see later.

Now, some folks might be thinking: “But Postgres is smart, right? Surely it can optimize that?” Here's the key: Postgres is smart, but it can't read your mind. Unless there’s a shortcut — like an index — it has to brute-force its way through all possible rows. 

Let’s put a number on this: if you double the size of the table, the query takes about twice as long. With no index, there’s no escape from that linear cost. That's why small tables seem fast but big tables suddenly become painful.

# ACTION: Let's look at how Postgres actually executes this query.
EXPLAIN ANALYZE SELECT * FROM orders WHERE customer_id = 42;

# Point to the output: see the words "Seq Scan"? That's 'sequential scan'.
# Note the number of rows examined, and the total time.
# Ask: Anyone spot any shortcut here? (Nope.)

# Now try a different WHERE clause, one with a value that's not present:
EXPLAIN ANALYZE SELECT * FROM orders WHERE customer_id = -99;
# Point out: Still full scan! Doesn't matter if there are 0 or 1000 matches — the cost is scanning all rows.

This is one of those moments that separates toy databases from production systems. The database can’t just guess a shortcut — it needs help.

So let’s step back: if the only way to find a value is to check every row, then as your business grows, your database gets... slower. Not because your queries got worse, but because the defaults just don’t scale.

What we need is a way to give Postgres a roadmap to look up exactly the rows it cares about, without wading through the rest. And that — spoiler alert — is the job of an index. But before we get there, let’s check if everyone’s clear on why this slowness happens.

**Checkpoint (1 min):** Suppose you run:
SELECT * FROM orders WHERE customer_id = 42;

Your orders table has 1 million rows and no indexes. What will Postgres do?

- [x] Scan each row one-by-one, checking if customer_id = 42 for each.
- Skip to the rows for customer_id = 42 instantly using internal magic.
- Use an implicit index automatically created for all columns.
- Search only the first 42 rows, then stop.

Alright, so we've seen the pain — and now we know why it happens. Next up, let's lift the hood: we'll see how B-tree indexes actually solve this, how they work internally, and why they’re the default in Postgres.


---
## B-tree indexes and how they work  ·  20 min

Alright, we've seen that even a simple `SELECT ... WHERE ...` can be painfully slow if the table's big enough. The million-row table from last segment? That wasn't even edge-case, just business-as-usual for real apps.

So—how does Postgres (or any database) get around this? The answer is: indexes. But not just any index—99% of the time, it's a B-tree index. That's not a buzzword: it's the algorithmic engine under the hood. Let's unpack it.

But before we get hands-on, quick reality check: what even *is* a B-tree? Advanced folks, you've probably heard of tries, hash maps, red-black trees, all that—so why does Postgres reach for B-trees specifically?

Here's the intuition: Imagine your table is an old-school library, but instead of books, you have millions of paper slips, one per row. No one wants to search them one by one. A B-tree is like a set of well-organized, multi-level card catalogs. Each level helps you rule out huge chunks of the data. Instead of checking *every* slip, you flip through the catalog, and in just a handful of moves, you've found the right spot—no matter how many millions of slips there are. That's how we get from linear to logarithmic lookup times.

Let's see this in action. I'm going to run a basic query to search for a value in our big `users` table—let's suppose we're searching for everyone named 'Alice'. No index yet, so Postgres has to check every single row:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE name = 'Alice';
```

ACTION: Type and run this. Point out the 'Seq Scan' in the plan, and the total time (probably a few hundred ms on our big table).

Notice: The plan says 'Seq Scan on users'. That's a full table scan—Postgres didn't have any shortcuts. It literally inspected every row.

Now, fingers crossed, let's add an index on `name` and see what happens next.

Creating a B-tree index is just one line in Postgres:

```sql
CREATE INDEX idx_users_name ON users(name);
```

ACTION: Run this. Point out: This is a B-tree by default—unless we specify otherwise. Most of the time, it's what you want for equality and range queries, which covers a huge chunk of real-world filtering.

Now, let's re-run the exact same query as before:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE name = 'Alice';
```

ACTION: Type and execute. Point out the plan this time: 'Index Scan using idx_users_name'.

See the dramatic drop in time? That's the B-tree magic. Instead of reading a million rows, Postgres navigates the tree—think maybe 3-4 lookups, no matter how much the table grows.

Alright, let me pause on what's happening under the hood for the advanced folks:

- A B-tree in Postgres is a balanced tree. Every value is placed so that the tree stays roughly flat, not spindly—a key property for consistent performance.
- Each node can have many children, unlike a binary search tree. This keeps the depth low—so even on massive tables, the number of steps stays tiny.
- When you insert or delete rows, Postgres quietly updates the B-tree. There's a cost here, but the payoff is instant lookups.

One misconception: it's not like a hash index (which only works for equality tests). B-trees handle both equality and range queries efficiently, which is why they're the default.

Beginner tip: If you're still picturing this as magic, that's normal—the point is, with the index, Postgres jumps straight to matching rows, instead of scanning everything.

**Checkpoint (1 min):** Let's check for a classic misconception: When you create a B-tree index on a column in Postgres, which of the following is TRUE?

- [x] Postgres can use the index to speed up queries filtering by that column, but inserts and updates may become slightly slower.
- Postgres will always use the index for any query involving that column, no matter what.
- The index only helps with exact (equality) matches, not range queries like `BETWEEN`.
- Indexes automatically clean themselves up if no queries use them.

Before we move on: the main pattern to remember is this—B-tree indexes are *incredible* for speeding up searches, but they're not free. There's a reason you don't just index every column. That trade-off? That's our next topic.

Let's dig into the flip side: when indexes start to become a liability—specifically, how they slow down writes and how unused indexes can bloat your database.


---
## Reading query plans with EXPLAIN ANALYZE  ·  25 min

Alright — we've seen how indexes can completely change the speed of a query. But here's the real question: how do we actually *see* what's happening under the hood when Postgres runs our SQL? How do we know if it's using our shiny new index, or falling back to a slow table scan?

Quick callback: You all know how to write SELECTs and WHEREs — but the database's "brain" when it figures out *how* to run your query? That's what we're looking inside now.

For this, we need our secret weapon: EXPLAIN ANALYZE. This is the X-ray machine for your queries. Let’s see it in action.

-- Let's start with a basic query on our users table (created earlier):
EXPLAIN ANALYZE SELECT * FROM users WHERE email = 'alice@example.com';

-- [Type this and run it.]
-- Point to the result: you'll see something like this (may vary):
-- Seq Scan on users  (cost=0.00..35.50 rows=1 width=52) (actual time=0.026..0.028 rows=1 loops=1)
--   Filter: (email = 'alice@example.com')
--   Rows Removed by Filter: 999

-- Narrate: The plan says 'Seq Scan' — that's a sequential scan. Postgres checked *every* row in the table, looking for our email.
-- Point out: The 'Rows Removed by Filter' — that's how many rows it had to check and skip. Not great for big tables.
-- Also highlight the 'actual time': that's how long it really took, not just an estimate.

-- Now let’s make sure Postgres can use an index. Recall: we created a B-tree index on email in the last segment.
-- Let's run the same query again, but after ensuring the index exists.
EXPLAIN ANALYZE SELECT * FROM users WHERE email = 'alice@example.com';

-- [Run and compare to before.]
-- Now the plan should say 'Index Scan' on users_email_idx (or similar).
-- Point to 'Index Scan': now Postgres jumps straight to the rows it needs, instead of checking every row.
-- Highlight the change in 'actual time' — usually way faster! Emphasize: The difference is night and day on big tables.

-- Let’s make things more interesting: what if we ask for something where there is no index?
EXPLAIN ANALYZE SELECT * FROM users WHERE LOWER(name) = 'alice';

-- [Type and run.]
-- Even if you have an index on name, the LOWER(name) function means Postgres can’t use it directly.
-- Point to the plan: back to a Seq Scan! Postgres gives up on the index because the function changes the value.
-- Explain: This is why sometimes your query is slow *even if* you made an index. Functions, types, data distribution — all can block the index.

-- One more example: what about a JOIN? Let’s see how indexes can help there.
EXPLAIN ANALYZE SELECT * FROM users JOIN orders ON users.id = orders.user_id WHERE users.email = 'alice@example.com';

-- [Type and run.]
-- Point out: You’ll see nested loops, possibly two index scans (if there’s an index on orders.user_id).
-- Explain node types: Seq Scan, Index Scan, Nested Loop.
-- For advanced folks: Point to 'loops' and 'rows' — how many times each node executed.
-- For beginners: Emphasize, each node is a step in the plan. Start at the top, follow down.

-- Optional: If plan is confusing or unexpected, discuss why Postgres might choose to ignore an index (small tables, bad statistics, etc).

Let’s step back: what are we actually looking at in these plans?
- The "Plan" is a tree — each node represents an operation (scan, join, filter, etc).
- The 'cost' numbers are Postgres's internal estimates — lower is better, but it's not time, it's a unitless score.
- 'actual time' is the stopwatch: how long this node took in reality.
- 'rows' is how much data flows through each step.

Common mistake: Just seeing 'Index Scan' and assuming the query is optimal. Not always! Sometimes an index scan can be slow if the index is on a huge range, or if it's a 'Bitmap Index Scan' instead (for many rows). Always check the actual time and row counts.

If you ever get stuck: EXPLAIN ANALYZE is your first-stop debugger. If you can read these plans, you can diagnose 90% of query pains.

**Checkpoint (1 min):** You run EXPLAIN ANALYZE on a query and see 'Index Scan' in the plan, but the query is still slow. What might be happening?

- [x] The index covers a large portion of the table, so scanning the index is almost as expensive as scanning the whole table.
- The index is corrupted and Postgres is ignoring it.
- Postgres always runs index scans quickly; this must be a bug.
- You need to ANALYZE the table after every SELECT query.

So, now we know how to read query plans and spot where our indexes are helping — and where they aren't. But, are indexes always good? Not quite. Next up, let's talk about the dark side: how indexes can actually hurt your database, especially when it comes to writes and maintenance.


---
## When indexes hurt: write costs and unused indexes  ·  20 min

Alright — so far we’ve been in the honeymoon phase with indexes. They make reads fast, everyone’s happy. But here's the uncomfortable truth: indexes are not free. In fact, they come with very real costs, and sometimes, they can even make your database slower overall. Let’s break this down with real-world impact, not just theory.

Here’s our guiding question: If indexes help SELECT queries go faster, why don’t we just add indexes on every column, for every possible search?

Let’s make this mistake so we can learn from it, live.

-- Add an unnecessary index
great, let’s index a column we hardly ever query on:

CREATE INDEX idx_email ON users (email);

-- Now let’s insert a few thousand rows (simulate batch registration):
INSERT INTO users (name, email) SELECT 'User' || i, 'user' || i || '@test.com' FROM generate_series(1, 5000) AS s(i);

-- And let’s time a similar insert with and without the index:
\timing on
-- First, drop the index:
DROP INDEX idx_email;
-- Insert again:
INSERT INTO users (name, email) SELECT 'BUser' || i, 'buser' || i || '@test.com' FROM generate_series(1, 5000) AS s(i);

-- Recreate the index:
CREATE INDEX idx_email ON users (email);
-- Insert again, now with index present:
INSERT INTO users (name, email) SELECT 'CUser' || i, 'cuser' || i || '@test.com' FROM generate_series(1, 5000) AS s(i);

-- Show execution times for both inserts.

Delivery notes:
- Run the insert without the index first; call attention to the timing.
- Now add the index, repeat the insert, point out the difference in elapsed time: generally, the one with the index is noticeably slower.
- Ask: why did INSERT slow down? Because every time we insert a row, Postgres not only updates the table, but also has to update every index — imagine maintaining extra ledgers every time you note something down.

So what happened?

Every time you insert or update a row, Postgres has to go and update the index structures. For B-tree indexes, that means shuffling data in those trees — not just appending. If you have two, three, ten indexes? The database is doing extra bookkeeping every single time you write.

Here’s the analogy that lands: Indexes are like registers at a supermarket. The more registers open, the faster checkout (SELECTs). But every new register you open also means more staff you have to schedule, more reconciliation, and more things that can go wrong. If you open a register that nobody ever uses? You’ve just created overhead for no gain.

Key takeaway: Indexes speed up reads, but SLOW DOWN writes.

Now, advanced folks: let’s go a layer deeper. There are two big write costs — and it’s not just INSERTs. First, every index needs to be kept up to date on every INSERT, UPDATE, and DELETE. This is called ‘write amplification’. The more indexes, the greater the multiplier on write workload. Second: more indexes mean more data to maintain, more stuff to vacuum, and more places for bloat and fragmentation. 

If you’ve ever had a table with five indexes and wondered why VACUUM takes ages, this is it. And yes, Postgres will keep updating those indexes even if nobody is using them — so a stale index on a rarely-used column is pure cost.

You can check index usage stats in Postgres’s system catalogs — advanced teams script this to prune unused indexes periodically.

Let’s call out a classic mistake: thinking you need an index just because the column is in a WHERE clause. (Callback: remember our basic SELECT/WHERE queries from before.) If the column is low-cardinality (like a boolean) or if you’re only searching on it occasionally, the index might never be used — but every write will still pay that tax.

**Checkpoint (1 min):** Suppose you add an index on a column that is almost never used for searching, and your table gets lots of INSERTs every second. What is the most likely consequence?

- The index will make SELECT queries much faster, regardless of how often it is used.
- [x] The index will slow down INSERTs, since it must be updated every time, but may not actually help SELECTs much.
- Indexes only affect SELECT speed, not INSERTs or UPDATEs.
- Adding more indexes always improves database performance.

Bottom line: only add indexes you actually need — those that get used in your real queries. And periodically, audit your schema for unused indexes. The cost isn’t just disk space, it’s write speed, maintenance, and overall DB health.

In production, unused or poorly-chosen indexes are a silent performance killer. Don’t let them sneak in.

Next, we’ll wrap up by recapping the biggest lessons from today — and give you a glimpse into more advanced indexing tricks you’ll want in your toolbox.


---
## Closing  ·  5 min

Alright, let's bring it full circle. Today, you felt firsthand why queries that look innocent on paper can grind to a halt when the dataset gets real. We cracked open exactly what happens inside Postgres when you hit 'run', and saw that—without an index—it's like looking for a friend's name in a phone book by reading every single line. Not fun, not scalable. 

Once we brought B-tree indexes into play, queries that were previously painful became instant. But then we yanked the rug out and showed that there's no free lunch—too many indexes or the wrong ones can turn a write-heavy system into a bottleneck, and unused indexes are just dead weight for your storage and maintenance budget.

Here's the cheat sheet from today: 
- Indexes are your leverage for fast lookups—but every one is a commitment, not a free ride.
- Always check your query plans. If you're guessing about performance, you're flying blind.
- Writes and storage do pay the price for your indexing decisions. It's not just about reads!

Now, for those of you already thinking a step ahead: we've only touched the default—B-trees. What about full-text search? What about JSONB, or geospatial queries? Why do some queries ignore our precious index and go for a sequential scan anyway? 

Next session, we're diving into advanced indexing—think GIN, GiST, BRIN—and how Postgres handles messy data and non-standard lookups. If you want to craft truly high-performance, flexible apps, that's where the magic (and the complexity) kicks in. Bring your weirdest queries. We'll see just how deep the rabbit hole goes.


=== QUALITY REPORT ===
{
  "checks": [
    {
      "name": "coverage",
      "passed": true,
      "detail": "all 4 agenda items covered"
    },
    {
      "name": "structure",
      "passed": true,
      "detail": "kinds=[<SegmentKind.OPENING: 'opening'>, <SegmentKind.AGENDA_ITEM: 'agenda_item'>, <SegmentKind.AGENDA_ITEM: 'agenda_item'>, <SegmentKind.AGENDA_ITEM: 'agenda_item'>, <SegmentKind.AGENDA_ITEM: 'agenda_item'>, <SegmentKind.CLOSING: 'closing'>]"
    },
    {
      "name": "timing",
      "passed": true,
      "detail": "90 min vs brief 90 (±9)"
    },
    {
      "name": "code_ratio",
      "passed": true,
      "detail": "40% code vs brief 40% (±10pp)"
    },
    {
      "name": "checkpoints",
      "passed": true,
      "detail": "4 checkpoints, need >= 4"
    },
    {
      "name": "transitions",
      "passed": true,
      "detail": "all present"
    },
    {
      "name": "no_reteaching",
      "passed": true,
      "detail": "clean"
    }
  ],
  "code_blocks_changed": 1,
  "defects_found": 4,
  "actions": [
    {
      "segment_position": 2,
      "defect": "The phrase 'if you're still picturing this as magic, that's normal' is slightly condescending and could alienate beginners by implying their confusion is expected or naive.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 4,
      "defect": "The lowercase 'great' at the start of the code walkthrough is inconsistent with the otherwise professional tone and capitalization throughout the script.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 4,
      "defect": "The analogy is somewhat forced and could be confusing, especially for advanced users who may find it imprecise (registers/staff/reconciliation).",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 4,
      "defect": "This statement assumes advanced teams already script index pruning, which may not be universally true and could be misleading for some audiences.",
      "action": "annotated",
      "detail": ""
    }
  ],
  "verdict": "needs_attention"
}
