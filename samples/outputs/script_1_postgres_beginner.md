# Indexing in PostgreSQL


---
## Opening  ·  5 min

Alright, everyone — let's start with a question. Have you ever written a SELECT query that looks perfectly reasonable — maybe just filtering by one value, nothing fancy — but when you run it, it just... sits there? 

You check your WHERE clause, you wonder if you messed up your JOIN, but nope — the query is just slow. Maybe it even times out. 

And the wild part? The table only has, let's say, 50,000 rows — not a million, not a billion, just a few tens of thousands. Why is this taking so long?

Let me see some hands: who here has ever run a query, waited, waited some more... and then started googling 'Postgres slow query'? That pain — that is what today's class is all about.

Now, let's connect this to what you already know. Back when you first learned SELECT and WHERE, it seemed like the database should just be able to find your data instantly, right? You tell Postgres which rows you want. How hard can that be?

Here's the piece that's not obvious: under the hood, unless we tell it otherwise, a database actually starts by looking through every single row — top to bottom — to find matches. It's called a 'sequential scan.' Imagine searching for a name in a phonebook by reading every entry, cover to cover. Fast, if there are ten names. Miserable, if there are fifty thousand.

Now, advanced folks — yes, you're already thinking: there are smarter ways to search. And that's exactly where we're heading.

But for the rest of us, the question is: if databases are so smart, why don't they already know how to 'jump' right to what we want? Why isn't there a shortcut?

That's our mystery for today. We're going to open the hood and see how databases do — and don't — help themselves. By the end of this class, you'll know how to make your queries fast on purpose — not just by luck.

So, let's get hands-on. I want you to actually feel how slow a simple query can get — and see why we can't just take fast lookups for granted. Ready? Let's dive into the pain.


---
## Why queries get slow  ·  15 min

Alright, let's get hands-on with why SELECT queries—which seem so simple—can get painfully slow as your tables grow. If you've only ever worked with a few hundred rows, the database feels lightning-fast. But what if your table has a million users? Ten million? Suddenly, everything slows down, and it's not at all obvious why.

Quick callback: Remember how you wrote SELECT ... WHERE ... last time? Nothing fancy—just filtering by a column. Well, the database is *not* magic. It doesn't always know exactly where your data is sitting. It has to look for it—or, worse, it has to look *everywhere*.

Let me give you a concrete, everyday analogy: Imagine searching for your friend's name in a physical phone book. If the phone book is sorted alphabetically, you jump straight to the right page. If it's just a giant pile of names in no order? You flip through *every* page. That's what a database does with a big table and no index.

-- Let's prove it: We'll run a simple query on a small table, then see what happens as the table grows. This is the pain!

-- Step 1: Create a table and insert a small amount of data.
CREATE TABLE people (
    id SERIAL PRIMARY KEY,
    name TEXT,
    age INT
);

INSERT INTO people (name, age)
SELECT 'Person_' || i, (random()*90)::int
FROM generate_series(1, 1000) AS s(i);

-- Step 2: Time a simple SELECT with WHERE clause.
EXPLAIN ANALYZE SELECT * FROM people WHERE name = 'Person_999';

-- Instructor delivery notes:
-- Type this out and point to the EXPLAIN ANALYZE output. Emphasize the total runtime (should be very fast) and note that PostgreSQL does a 'Seq Scan'—a sequential scan through the whole table! Highlight the words 'Seq Scan' in the output, and ask: "Is this what you expected? Why doesn't it just jump to the right row?"

Did anyone notice the words 'Seq Scan' in that output? That's our hint: PostgreSQL just walked through the entire table, row by row, looking for 'Person_999'. With 1,000 rows, that's almost instant. But now—let's imagine this table has grown to 10 million rows, like a real user database. What happens now?

Why is this slow? Let's spell it out: For every query with WHERE name = '...', the database starts at the first row, checks the name, then the second row, and so on—all the way to the end. It's like checking every name tag at a stadium to find your friend! Which means: the time taken is directly related to the *number of rows*.

Common misconception time: It's easy to assume that a WHERE clause is "smart"—that it means 'jump straight to the result.' That's not true, unless the database has some kind of map—an index. Without it, WHERE just means 'filter each row as you see it.'

**Checkpoint (1 min):** Checkpoint: Which of the following best describes what happens when you run a query like SELECT * FROM people WHERE name = 'Alice' on a table with no index on 'name'?

- [x] The database reads each row one by one, checking if 'name' matches 'Alice', until it finds all matches.
- It searches only the rows where 'name' is likely to be 'Alice', skipping the rest automatically.
- It uses the WHERE condition to instantly jump to the location of 'Alice' in the table.
- It first sorts the table by 'name' and then checks for 'Alice'.

So: As your data grows, queries that were once instant start to crawl. That's the pain point that motivates *indexing*. Next up, let's see what indexes actually are, and how they help the database skip straight to the rows we want—no more flipping through every single page.

Alright, let's lift the hood: coming up, we'll break down B-tree indexes—what they are, how they work, and why they're the default in PostgreSQL.


---
## B-tree indexes and how they work  ·  20 min

Alright — we felt the pain: our SELECTs with WHERE clauses got slow as the table grew. Let's laser in on *how* databases actually speed that up: it's all about indexes.

First, what's an index? Think of an index in a book. If I tell you “Find me page 392 where ‘Polymorphism’ is mentioned,” you don’t flip through every single page! You jump to the index at the back, find ‘Polymorphism,’ and instantly jump to the right page. Databases work in a similar way — but instead of pages, they're helping you find rows.

But here's the catch: not all indexes are built the same way. PostgreSQL, by default, uses something called a B-tree index. Let's unpack what that means, and why it's so effective.

Imagine your data table as a giant, unordered list — like a messy pile of exam papers. If you want to find the paper for 'Amit Sharma,' you'd have to check each one, top to bottom. That's what happens WITHOUT an index: a full table scan, every row checked.

Now, imagine someone sorted those papers alphabetically and built a system of labeled folders, so you can skip big chunks. That's what an index does: it organizes things for fast lookup. 

So why B-tree? A B-tree is sort of like a super-organized filing cabinet, where every time you check a label, you instantly know which half of the remaining folders to skip. It's not just a list — it's a branching, layered system. This lets the database skip over most of the irrelevant data in just a handful of steps, no matter how huge the table is.

For those curious — the "B" doesn't stand for binary! It stands for "balanced" — as in, the tree is always kept well-balanced so you never end up with a lopsided search that gets slow again. (Advanced folks: yes, this is a multi-way search tree, not strictly binary.)

Let's see it in action! I'm going to create an index on the 'users' table we were querying earlier.

Type and narrate:

```sql
-- Create an index on the email column
CREATE INDEX idx_users_email ON users(email);
```

Point at what happens: PostgreSQL doesn't show much output, but the index is now built.

Type and narrate:

```sql
-- Now let's run our SELECT again:
SELECT * FROM users WHERE email = 'amit.sharma@example.com';
```

"Notice: the query still *looks* the same, but now Postgres can use the index to jump straight to the right row, instead of checking every user."

Pause for a moment — point out: There’s no visible difference yet, but behind the scenes, the search strategy has changed. We'll prove it in the next segment.

Common misconception alert: Some people think an index is just a sorted copy of a column. But actually, a B-tree index is more like a tree structure — split into levels, letting the database skip huge chunks at each decision. It's the difference between searching a sorted list (which still takes time) and following a map with signposts at every fork.

And for those who like to peek under the hood: a B-tree index in Postgres stores pairs of (key, row location), and keeps itself balanced as you insert/delete — meaning performance doesn't degrade over time. That's why it's the default.

Quick recap so far: Indexes let you AVOID scanning the whole table. B-trees, specifically, let you do this efficiently for a wide range of queries — especially WHERE clauses with equality or range conditions.

**Checkpoint (1 min):** Checkpoint! Which of these best describes a B-tree index in PostgreSQL?

- [x] A balanced tree structure that lets the database quickly narrow down to the right row by following branches, skipping most data.
- A simple sorted list of all values in a column, scanned from top to bottom.
- A full copy of the table, stored in reverse order, to speed up backward searches.
- An in-memory cache of recently used rows, so the database doesn't have to hit disk.

For those who want to go deeper: There are other types of indexes — Hash, GIN, GiST — but B-tree is the default because it handles most cases well: equality checks, sorting, ranges. We'll see some edge cases later, but for now, if you hear 'index' in Postgres, think 'B-tree.'

Alright, we've set the stage. Next up, we're going to actually *see* how Postgres decides when to use an index (and when it doesn't!), using a tool called EXPLAIN ANALYZE.

Let's move from theory to evidence: time to peek into Postgres's brain and watch how query plans change once you have an index. Get ready for EXPLAIN ANALYZE!


---
## Reading query plans with EXPLAIN ANALYZE  ·  25 min

Alright — we've talked about why B-tree indexes help speed up lookups. But how do you KNOW if your query is actually using an index, and how much it helps? It's like having a fancy express lane at the supermarket — but unless you check the CCTV footage, you don't know if the cashier is actually sending people through it!

PostgreSQL gives us that CCTV footage in the form of something called EXPLAIN ANALYZE. This command shows us, step by step, how the database plans and executes your query. Today, we're going to learn how to read that plan like detectives. We'll see what changes when an index is missing, and what improves when we add it.

Let's warm up. We're going to run a basic SELECT query on our users table — the same one we've been using. No index on the email column yet.

Type and run:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE email = 'testuser@example.com';
```

(Point to the output)

Notice the first line: 'Seq Scan on users' — that's PostgreSQL telling us, "I looked at EVERY row, one by one, to find your result." For a small table, that's fine. But imagine a table with millions of users... that could take seconds or more.

Pause here — classic misconception coming up: Many people see 'Seq Scan' and panic. Is this always bad? Not necessarily! For tiny tables, or when you need most of the rows, sequential scan can actually be faster. But as your data grows — or when you're only looking for one user out of a million — it becomes a bottleneck.

So, how do we help PostgreSQL avoid that full table walk? Let's add an index!

Let's create a B-tree index on the email column.

Type and run:

```sql
CREATE INDEX idx_users_email ON users (email);
```

Now, run the same query as before, but with EXPLAIN ANALYZE:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE email = 'testuser@example.com';
```

(Point to the new plan)

See the difference? This time, the first line should say something like 'Index Scan using idx_users_email'. PostgreSQL is now using the index to jump directly to the right row, like flipping straight to the right page in a phonebook instead of reading every name.

Now, let’s break down what EXPLAIN ANALYZE is actually showing us, line by line. For the beginners: The top line tells you what access method was used (Seq Scan vs Index Scan). The 'actual time' numbers show start and end times for each step — lower is better. The 'rows' count shows how many rows each step processed. If you see high numbers here and you're expecting just one row, that's a flag.

For those who've read query plans before: notice the difference between 'Index Scan' and 'Bitmap Index Scan' that sometimes appears when you have more complicated WHERE clauses or multiple indexes. We'll see those in advanced sessions, but keep an eye out for those terms!

Let's try a query that returns a LOT of users — say, everyone from a particular city. Run:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE city = 'Pune';
```

(Point out: if we don't have an index on city, we're back to Seq Scan.)

Now, let's add one:

```sql
CREATE INDEX idx_users_city ON users (city);
```

And re-run:

```sql
EXPLAIN ANALYZE SELECT * FROM users WHERE city = 'Pune';
```

(Point to the plan) 

Sometimes, even with an index, PostgreSQL might STILL pick a Seq Scan. Why? If a huge percentage of users live in Pune, it's actually faster to read the whole table than to hop all over the place using the index — like grabbing an entire shelf of files at once, instead of picking each one individually from different cabinets.

**Checkpoint (1 min):** When you see 'Index Scan' in the EXPLAIN ANALYZE output, which of the following is TRUE?

- [x] The database used an index to access some or all of the rows, but this isn't always the fastest method.
- It means the query will always be faster than a Seq Scan, regardless of table size or number of matching rows.
- It means the database used every index available on the table.
- Index Scan only happens when there’s exactly one row that matches the WHERE clause.

So, EXPLAIN ANALYZE is our microscope for query performance — it tells us not just what the database planned to do, but what it actually DID, and how long it took. The trick is to use it before and after you add an index, and whenever you’re tuning queries. And for the advanced folks: you can even use settings like enable_seqscan to force PostgreSQL's hand — but that's a rabbit hole for another day.

Now — we've been hyping up indexes for speed. But are they always a free lunch? Not quite. Next, we'll see the other side: when indexes can actually slow things down, or eat up more space than they're worth.

Let's move on and look at the trade-offs: how indexes can slow down writes and bloat your database if you're not careful.


---
## When indexes hurt: write costs and unused indexes  ·  20 min

Alright, let’s switch gears. Up to now, indexes have been the hero of our story: they saved our queries, made us look smart in front of managers. But it’s time to talk about the fine print — the part most devs learn the hard way.

Let’s imagine: you’re organizing receipts in a folder. If you add a labeled tab for every single store and every year, sure, finding one receipt is fast. But now, every time you stick a new receipt in, you have to update ALL those tabs. Suddenly, adding receipts is slow — and some tabs you never even use.

This is exactly what happens with indexes in a real database.

So, why do indexes slow down writes? Whenever you run an INSERT, UPDATE, or DELETE, PostgreSQL isn’t just touching your main table. It’s also juggling all your indexes — updating them so they stay in sync. 

The more indexes you have, the more work the database does behind the scenes. And if you have indexes you almost never use? That’s wasted effort and wasted disk space.

-- Let's see this in action. We'll time two inserts: one with just the basic table, and one after adding two more indexes.

-- Step 1: Make a copy of our users table for a fresh start.
CREATE TABLE users_no_index AS SELECT * FROM users;

-- Step 2: Time an insert on the no-index table.
\timing on
INSERT INTO users_no_index (id, name, email) VALUES (100001, 'Tester NoIndex', 'tester_noindex@example.com');
\timing off

-- Step 3: Now add two indexes, one on name, one on email.
CREATE INDEX idx_users_name ON users_no_index(name);
CREATE INDEX idx_users_email ON users_no_index(email);

-- Step 4: Time another insert (same table, now with two indexes).
\timing on
INSERT INTO users_no_index (id, name, email) VALUES (100002, 'Tester WithIndex', 'tester_withindex@example.com');
\timing off

-- As you type and run this:
- Pause to narrate between each step. When you run timing, point out the duration after each insert.
- Draw attention to the difference: The insert after adding indexes usually takes noticeably longer, especially on big tables, but even in our small example you might see the number tick up. Explain: "With indexes, PostgreSQL has to update the index 'bookmarks' too. That's overhead on every write."

Let’s make sure this lands: indexes are NOT free. If you index every column “just in case,” your writes can crawl. And you’re burning disk space. 

For those who like numbers: Postgres stores each index separately; on a big table, a single index can be gigabytes. Now imagine having five that nobody queries on!

So how do you spot unused indexes? PostgreSQL keeps stats — but as a rule: if a column is rarely searched or filtered (remember those basic WHERE queries from earlier?), it’s usually not worth indexing.

And for tables that get written to a LOT (like logs or analytics events)? Index only what you absolutely need for reads.

-- Let's peek at index usage in PostgreSQL. The system table pg_stat_user_indexes shows us how often each index gets scanned.

SELECT relname AS table_name, indexrelname AS index_name, idx_scan AS times_used
FROM pg_stat_user_indexes
WHERE relname = 'users_no_index';

-- Narrate: "See here, idx_scan is how many times Postgres has actually used each index. If it's always zero after a while, that's a big red flag: you may have an index that's just taking up space and slowing down writes."

**Checkpoint (1 min):** Which scenario is most likely to make your database writes (INSERTs/UPDATEs) slow down noticeably?

- Using an index only on columns that are rarely updated
- Adding several indexes on columns that are never used in queries
- [x] Adding many indexes, especially on columns that are never filtered or searched
- Adding a unique constraint on the primary key only

So, takeaways: Indexes are powerful — but not free. Be strategic: index what you search, not just what you have. And keep an eye on your write-heavy tables — every extra index is like another tab in your receipts folder: handy only if you actually use it.

Next up, we’ll zoom back out: recapping the big wins of smart indexing, and looking at what comes after — when you need to go beyond B-trees. Bring your final questions!


---
## Closing  ·  5 min

Alright, let's bring it all together. Today we started with a simple pain: slow queries—even when our SQL looks innocent and short. We saw that sometimes, underneath, the database is doing a LOT more work than we realize, especially as our tables grow. That pain set the stage for everything else.

We dove into what an index actually is: not magic, not a silver bullet, but a carefully organized structure—like the index at the back of a textbook, telling the database exactly where to look, instead of forcing it to read every single page.

We zoomed in on B-tree indexes, the backbone of most lookups in PostgreSQL. Remember, this tree is balanced for fast searching, just like a well-organized library shelf, and it's the reason most queries can go from 'minutes' down to 'milliseconds.'

But we didn’t just talk theory—we saw it live, cracking open query plans with EXPLAIN ANALYZE. You saw how the database chooses to use (or ignore) an index, and how an index that isn't quite right can actually be dead weight. And for those of you thinking ahead—yes, we saw that every index comes with a cost: slower writes, and sometimes wasted disk space. Like adding more shortcuts to your phone: each one can save you time, but too many makes the phone itself slower and messier.

So, if you remember one thing: Indexes are your main tool to speed up SELECTs, but every index is a trade-off. Use them where they're needed, monitor them as your data grows, and never be afraid to peek under the hood with EXPLAIN ANALYZE.

For those continuing—next time, we'll explore other types of indexes (like GIN and GiST), and even cases where B-tree isn't enough. But for now, the floor is open. What questions do you have? Anything still fuzzy or surprising about what we saw today?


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
      "detail": "31% code vs brief 40% (±10pp)"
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
  "code_blocks_changed": 6,
  "defects_found": 3,
  "actions": [
    {
      "segment_position": 2,
      "defect": "The script creates an index and claims that the query will now use the index, but does not actually demonstrate or prove this in the code or narration. It says 'we'll prove it in the next segment,' but this leaves a gap where the claim is made without evidence, which could confuse beginners who expect to see a difference immediately.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 3,
      "defect": "The mention of 'Bitmap Index Scan' introduces a new concept (bitmap scans) without any explanation or context, which may confuse beginners and is not followed up in this session. It is also not necessary for the learning objectives of this class.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 4,
      "defect": "The code and narration imply that adding indexes will noticeably slow down inserts, even on a small table. In practice, with only a few rows, the timing difference may be negligible or not visible at all, which could lead to confusion or skepticism among attentive students.",
      "action": "annotated",
      "detail": ""
    }
  ],
  "verdict": "needs_attention"
}
