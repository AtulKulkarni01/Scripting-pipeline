# Caching strategies in system design


---
## Opening  ·  5 min

Alright, quick show of hands—who here has ever clicked on a button in an app, waited... and waited... and started wondering if it crashed? Maybe you smashed refresh, or your boss pinged you: "the site is slow again!"

That pain—slow response, laggy apps, overloaded servers—that's the enemy we're fighting today. And if you've ever been on-call at 3am because traffic spiked and your system couldn't keep up, you know this pain on a whole new level.

Why do these slowdowns happen? If you remember the HTTP request lifecycle from earlier sessions: every request has to travel all the way to your backend, hit the database, maybe do some heavy lifting, and only then can it send a result back. Multiply that by thousands of users, and things grind to a halt.

Now, two big things are at play here: LATENCY—the time users wait for a result; and LOAD—the work your servers do to handle all those requests. Caching is our secret weapon against both.

Think of a cache like your own personal sticky note: instead of opening your laptop to check your bank balance each time, you jot the latest balance on a post-it. Most of the time, you just glance at the note—way faster. Only when something changes do you go check again. 

For those who like numbers: if fetching from your DB takes 100ms, but grabbing from cache is 2ms? Over a million users, that's massive time and cost savings.

But—how do we actually make this work in real systems? How do we keep that sticky note updated, avoid serving stale data, and make sure things don't break under crazy load?

That's what we'll break down today. We'll go from the most beginner-friendly strategy—cache-aside—to more advanced ones—write-through and write-back. Along the way, we'll see real code, real trade-offs, and even where things go wrong in the real world. 

And for the advanced folks, don't worry—we'll get into consistency issues, edge cases, and how these strategies work at scale.

Let's start by digging deeper into why caching is such a powerful tool for tackling latency and load in our systems, building from what you already know about request flow and bottlenecks.


---
## Why caching: latency and load  ·  10 min

Alright, let’s get concrete: you launch your awesome new web app, traffic is flowing, but suddenly users start complaining, "Why is everything so slow?" Or worse, your backend servers are melting under the load, even though you just scaled up your load balancer last week. 

So—what’s actually happening here? Let’s connect some dots from the HTTP request lifecycle you’ve seen before. Remember: every time a user clicks, a request travels all the way from their browser, through the internet, into your load balancer, and finally to your application server. If every request hits your backend database, especially for data that rarely changes, you’re paying a huge cost in time (latency) and server resources (load).

Let’s break these two pain points down:

First: **Latency.**
Latency is the time it takes for a user to get a response. Think about waiting in a long coffee shop line, even when you just want a black coffee. If your backend has to brew a fresh cup for every customer, lines get long. But if you’ve got a pot ready—a cache!—customers are in and out.

Second: **Server Load.**
This is about how hard your backend servers are working. Imagine your kitchen staff brewing each cup from scratch. If 10,000 people show up, your staff is toast. Caching is like making a big pot once and serving it over and over, saving your staff (servers) for the tricky, custom orders only.

Quick pause: Some folks think, "But we have load balancers!" Load balancers are great—they spread requests around so no single server gets buried. But they don’t make your servers any faster or reduce database hits. If every server is still doing slow work, all you’ve done is spread the pain. 

Caching attacks the root: do less work for common, repeated requests. It directly improves latency (snappier responses) AND reduces load (less backend slog). For those who know about throughput: caching increases it, because servers can handle more requests when each one is cheaper.

Here’s another real-world example: think about Google Search. If every search went straight to the raw index, results could take seconds. Instead, Google caches popular results right at the edge—so when a million people search "weather," you get your answer almost instantly. That’s caching at work: lower latency and less backend grind.

**Checkpoint (1 min):** Which scenario is caching *least* likely to help with?

- [x] Returning up-to-the-minute stock prices that change every second
- Improving load times for frequently accessed product pages
- Reducing server strain for data that rarely changes
- Making popular news articles load faster

So now we’re clear on why caching matters—let’s dive into how it’s actually done. Next up: the three classic caching strategies. We’ll start simple with cache-aside, then build up from there.


---
## Cache-aside vs write-through vs write-back  ·  18 min

Alright — we’ve seen *why* caching matters: those slow trips to the database and overloaded servers. Now, how do we actually do it in code? There are three classic caching strategies you’ll see pretty much everywhere: cache-aside, write-through, and write-back. Each one changes where your data actually lives, when it gets updated, and what can go wrong if a server crashes. 

Let’s make this real. Imagine your database is your kitchen, and your cache is your fridge. When you want a snack (data), do you check the fridge first, or go straight to the kitchen every time? And, when you buy new groceries (write data), do you put them in the fridge, the kitchen, or both?

Let’s start with the most common and beginner-friendly: **cache-aside**.

Here’s the pattern, step by step:
1. App needs data (say, user profile).
2. Check if it’s in the cache (our fridge).
3. If it’s there: great! Use it.
4. If it’s *not*: go to the database (the kitchen), get it, then put it into the cache for next time.

For writes (putting in new groceries): update the database first, then *manually* update or remove the entry in cache.

**Why is this so common?** Because it’s simple and explicit — you, the app, are in charge. But, it’s also where a lot of beginners trip up: forget to update the cache when you write, and your users see stale data. Advanced folks: you might notice this can cause a read-after-write inconsistency if two requests race — we’ll come back to that.

# Demo: Cache-Aside in Python-like pseudocode

def get_user_profile(user_id):
    # Step 1: Check cache
    profile = cache.get(user_id)
    if profile is not None:
        print(f"Cache hit for {user_id}")
        return profile
    # Step 2: Cache miss—fetch from DB
    print(f"Cache miss for {user_id}, fetching from DB")
    profile = db.fetch_user(user_id)
    # Step 3: Store in cache
    cache.set(user_id, profile)
    return profile

# When updating:
def update_user_profile(user_id, new_profile):
    db.update_user(user_id, new_profile)
    cache.delete(user_id)  # Easiest: just invalidate; could also update
    print(f"Updated DB and invalidated cache for {user_id}")

# What you see: Try calling get_user_profile twice — first, it's a miss (DB fetch), second, it's a hit (cache).
# Then, update_user_profile, and call get_user_profile again — should see a miss, since cache was invalidated.

Before we move on: quick check — what’s the main thing that can go wrong here? Right: you forget to delete or update the cache after writes, so users get stale data. Or, if you have multiple app servers, you might get a race where cache is repopulated before the DB finishes updating. (Advanced folks: this is the classic cache stampede/data inconsistency pitfall.)

Now — let’s dial up the reliability with **write-through caching.**

Here’s how it works:
- When you *write* data, you write to BOTH the cache and the database, in one atomic operation. The app always does both.
- When you read: you still check the cache first (fridge). If it’s not there, fetch from DB, then store in cache.

**What’s better here?** You don’t risk forgetting to update the cache after a write, because writes always go through both. But! This can make writes slower, since you’re waiting on the cache and DB every single time. Still, it’s much safer if users can’t tolerate stale reads.

# Demo: Write-Through in Python-like pseudocode

def set_user_profile(user_id, profile):
    # Write to both cache and DB
    cache.set(user_id, profile)
    db.update_user(user_id, profile)
    print(f"Wrote to cache and DB for {user_id}")

# On read:
def get_user_profile(user_id):
    profile = cache.get(user_id)
    if profile is not None:
        print(f"Cache hit for {user_id}")
        return profile
    print(f"Cache miss for {user_id}, fetching from DB")
    profile = db.fetch_user(user_id)
    cache.set(user_id, profile)
    return profile

# What you see: set_user_profile writes to both; get_user_profile should always see up-to-date data in cache after a write-through.

Let’s zoom out and compare these two. Cache-aside gives you flexibility — you control the cache, but you have to remember to keep things in sync. Write-through is safer for consistency, but can be slower for writes, and you’re now writing data twice every time. And if the cache fails, your write might partially succeed (DB updated, cache not) — advanced folks: think about what to do here.

Alright, advanced aside — **write-back**. Sometimes called write-behind, this is the trickiest. Here’s the idea:
- All writes go *only* to the cache. The cache then writes back to the DB *later*, in batches or after some delay.

Super fast writes (all in memory), but what happens if your cache server crashes before it syncs to DB? You lose all recent writes. That’s why you’ll rarely see this except in highly tolerant systems or where you can afford some data loss (think: analytics, not banking).

Let’s sum up with a quick analogy for all three. Imagine you’re keeping a log of expenses:
- Cache-aside: You check your notebook first (cache). If it’s not there, you dig up an old receipt from a box (DB) and then copy it into the notebook for next time. When you buy something new, you write it in the receipt box (DB), and then later update or erase it in your notebook (cache).
- Write-through: Every time you buy something, you write it in *both* the notebook and the receipt box right away.
- Write-back: You only write in the notebook for now; at the end of the week, you copy all the new entries into the receipt box. If you spill coffee on your notebook before copying — you’re out of luck!

**Checkpoint (1 min):** In the cache-aside pattern, who is responsible for updating the cache when data changes?

- [x] The application explicitly updates or invalidates the cache after database writes.
- The cache automatically detects and updates itself when the DB changes.
- The database sends updates to the cache via triggers.
- No one – the cache is only used for reads, not writes.

For those who’ve seen these before: the trade-off axis is write latency vs. consistency vs. failure handling. Write-through often needs distributed transactions or idempotent operations to stay safe under retries/failure. Write-back is dangerous unless you have a highly reliable, persistent cache layer — which is rare outside of specialized systems.

But no matter which you pick, you *still* have to worry about the cache going out of date. So, how do we keep cached data fresh, and what happens when a cache might get stuck with bad data? That’s what we’ll tackle next: cache invalidation and TTLs.

Next up: even with the best caching strategy, stale data and invalidation become your next headache. Let’s break down how TTLs and invalidation policies keep your cache fresh — and why they’re so tricky in practice.


---
## Cache invalidation and TTLs  ·  12 min

Alright, we’ve talked about the three main caching strategies—cache-aside, write-through, write-back. But here’s the thing: no matter which caching strategy you use, the real world is messy. Data *changes* in your database, but your cache doesn’t magically know about it. So the hard question becomes: when (and how!) do we get rid of old or incorrect cache entries? This is called **cache invalidation**.

For those new to this: 'Invalidation' just means kicking out, or updating, stuff in your cache when it's no longer correct. Imagine your cache as a fridge—a really big one. Sometimes, the milk goes bad, or someone changes the label. If you don’t throw out the old milk, someone’s eventually drinking something gross.

So, two things you'll hear a lot in this world:
- **Cache invalidation**: How do we remove or update incorrect data in our cache?
- **TTL** (Time-To-Live): How long do we keep something in the cache before *automatically* throwing it out, even if nobody says otherwise?

And this all leads to a classic pain point: consistency. The moment the real data changes, your cache might still show the *old* data. What happens next depends on your invalidation strategy.

Let’s ground this. Suppose we’re building an e-commerce site. We cache product prices for fast lookups—no one wants to wait for a database read every time. But say the price of a T-shirt changes in the database. If we don’t update—or invalidate—the cached price, users keep seeing the wrong number! Suddenly, you’re selling T-shirts at last week’s price, or worse, the user checks out and gets a rude surprise at payment. 

This is why cache invalidation is considered one of the two hardest problems in Computer Science. (The other is naming things. Yes, really.)

Okay, so how do systems *actually* invalidate cache entries? There are a few main ways:

1. **Explicit Invalidation**: On a write (say, price update), your app also removes or updates the cache entry. This is what cache-aside often does.
2. **TTL (Time-to-Live)**: Every cache entry gets a timer—say, 5 minutes. After that, it expires automatically. If the T-shirt price changes, but the cache isn’t explicitly updated, the wrong price will live in the cache until the TTL runs out. 
3. **Combination**: Many real systems use both: explicit invalidation *and* a TTL fallback. 

For those who’ve built larger systems: you’ve probably seen how hard it is to keep caches in sync when data gets updated in unexpected ways—or from outside the core app. TTLs are your safety net, but they’re not magic. We’ll look at the trade-offs in a second.

# Let’s live-code a TTL example using a simple in-memory cache (dictionary) with expiry times

import time

# Simulate a naive in-memory cache with TTL
cache = {}

# Helper to set a key with value and TTL (in seconds)
def set_cache(key, value, ttl):
    expires_at = time.time() + ttl
    cache[key] = (value, expires_at)
    print(f"[CACHE SET] {key} = {value} (expires in {ttl} seconds)")

def get_cache(key):
    item = cache.get(key)
    if not item:
        print(f"[CACHE MISS] {key}")
        return None
    value, expires_at = item
    if time.time() > expires_at:
        print(f"[CACHE EXPIRED] {key}")
        del cache[key]
        return None
    print(f"[CACHE HIT] {key} = {value}")
    return value

# Demo: Set a price with TTL 2 seconds, get it, wait, then get again
set_cache('tshirt_price', 499, 2)
get_cache('tshirt_price')
time.sleep(3)
get_cache('tshirt_price')

Let’s see what happened in that code:
- We set 'tshirt_price' in the cache with a TTL of 2 seconds.
- The first `get_cache` call loads it just fine—a cache hit.
- After we sleep for 3 seconds (so: TTL expired!), the next `get_cache` call reports an expired entry and returns a miss.

So, TTLs are like setting an alarm clock on your fridge. Once it goes off, that item gets tossed—no matter what. 

But here’s where beginners and even many experienced engineers fall into a trap: Just having a TTL doesn’t mean your cache is always *safe*. If the price changes 1 second *after* setting the cache, but the TTL is 2 minutes, you’re serving stale data for the next 1:59. Oops. That’s why explicit invalidation—when you *know* data changed—is so important.

So, how do you pick a TTL? There’s no universal answer—it’s a trade-off:
- **Short TTL**: Fresher data, but more cache misses (more load on database).
- **Long TTL**: Fewer misses, but more risk of staleness.

Many real systems start with a safe short TTL (like 5 minutes), monitor the impact, and adjust based on how often data changes and how painful it is to be wrong.

Quick advanced aside: Some high-scale systems use *dynamic TTLs*—where the TTL is calculated based on the data’s volatility. For example, prices that rarely change get longer TTLs than flash sales. Tools like Redis even let you script this!

To wrap up this section: there’s no single right answer for invalidation and TTLs. The best systems use a mix: explicit invalidation *plus* a TTL fallback. And all of them carefully tune TTLs for their real-world needs. If you only remember one thing: forgetting to invalidate is way more expensive than invalidating too often!

But what if your cache gets hammered by a thousand requests *right* as the TTL expires? That’s the infamous 'thundering herd' problem—and it can hurt even the best cache setups. Let’s see what that looks like, and how to fix it.


---
## Thundering herd and how to prevent it  ·  10 min

Alright — let's pull the curtain back on one of those sneaky problems that can surprise even experienced engineers: the thundering herd. 

Imagine you're at a food court, and everyone is waiting for the one and only biryani counter to open. The shutter rolls up, and suddenly, a stampede — everyone rushes at once, overwhelming the poor chef. 

In our systems, this happens when a popular cache entry expires or is evicted — suddenly, *every* request for that data hits the backend at the same time. Instead of reducing load, our cache just set us up for a mini traffic jam.

Here's the thing beginners usually assume: "If I have a cache, my backend is safe." But advanced folks know — when that cache goes cold, you can get *more* load than if you never cached at all! Let's make this concrete.

Suppose we have 1000 users requesting the latest product list. The cache's TTL expires at 2pm, and all 1000 requests come in at 2:00:01. What happens?

Our cache-miss handler sends *all* 1000 requests straight to the database. The DB is flooded — and your SREs are not happy.

So: how do we actually fix this? Let's see the naive code, then talk best practices.

# Let's simulate our naive cache-aside handler:
def get_product_list():
    data = cache.get('product_list')
    if data is None:
        # Simulate a slow DB call
        data = db.query('SELECT * FROM products')
        cache.set('product_list', data, ttl=60)  # 1 min TTL
    return data

# In reality, if 1000 threads run this at once after expiry...
# ...they all hit db.query. No coordination!

What's the real fix? We need to let *one* request rebuild the cache, while others wait or serve stale data. This is called cache stampede protection, or sometimes 'dog-pile protection.'

Advanced aside: Some systems use distributed locks (like Redis SETNX) so only one thread repopulates the cache. Others use 'serve stale' — keep returning the old value for a grace period while one request refreshes in the background.

Beginners: Don't worry about the lock code for now. The big idea is — you don't want your DB hammered by everyone at once. You want to coordinate!

**Checkpoint (1 min):** Which of the following *best* describes the thundering herd problem in caching?

- [x] When many requests simultaneously miss the cache and all hit the backend, causing overload.
- When cache entries are never refreshed, leading to stale data.
- When the system continues to serve from cache even after data has changed in the database.
- When the cache server itself becomes a single point of failure.

Alright — we’ve seen how even a good cache can go wrong if we don’t handle expiry carefully. Next, let's connect this back to the bigger system: what kind of cache invalidation strategies (and TTL choices) make this problem worse or better?

So, now that you've seen how thundering herd sneaks up on us, let's wrap up by zooming out: how do all these caching strategies, TTLs, and invalidation rules fit together in robust, real-world systems?


---
## Closing  ·  5 min

Alright folks, let's bring it all together. Caching isn't just some performance trick—it's one of those levers you pull in system design to make everything snappier, cheaper, and more robust. Today, you saw *why*—users hate waiting, and servers hate doing the same work over and over. Caching buys you both speed and breathing room.

Let's recap the three classic strategies:
- **Cache-aside:** You, the application, are in charge. Check the cache first; if it's not there, get it from the DB and remember to update the cache for next time.
- **Write-through:** Every time you write, you update both the cache and the DB *in the same flow*. It's simpler for reads, but you pay a penalty on every write.
- **Write-back:** Here, you write only to the cache, then update the DB *eventually*. Faster for writes, but risky—if the cache crashes before syncing, you could lose data.

For everyone: If you ever find yourself mixing these up, just remember—cache-aside is lazy, write-through is eager, write-back is the risk-taker. Each fits different business needs and risk appetites.

Common confusion alert: Beginners often think 'cache invalidation' is just deleting stuff. Not quite! It's more like setting an expiry date or watching for changes to your real data. TTLs (time-to-live) are your safety net—but pick them wrong and your cache is either useless or dangerously stale. For everyone, the big takeaway: almost all real-world caching bugs come from bad invalidation, not slow code.

Quick word for those who want to go deeper—advanced folks, you probably noticed that even the most careful caching can break down under pressure. The thundering herd problem, for example, happens when *everyone* misses in the cache at once, overloading your backend. Solving it is about smart coordination, not just smarter caching. In high-scale systems, these edge cases matter just as much as the happy path.

So, what's next? Caching is just one tool in your kit. As you build bigger systems, you'll be thinking about consistency across data centers, database sharding, and more. For now: if you understand *when* to cache, *how* to keep it fresh, and *what* can go wrong, you're ahead of 90% of devs out there. Go break stuff, cache responsibly, and keep asking "what's the failure mode here?"—that's the real mindset of a great system designer.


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
      "detail": "60 min vs brief 60 (±6)"
    },
    {
      "name": "code_ratio",
      "passed": true,
      "detail": "18% code vs brief 20% (±10pp)"
    },
    {
      "name": "checkpoints",
      "passed": true,
      "detail": "3 checkpoints, need >= 3"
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
  "code_blocks_changed": 3,
  "defects_found": 5,
  "actions": [
    {
      "segment_position": 2,
      "defect": "The explanation of cache-aside writes is slightly misleading: it says to update the database first, then update or remove the cache, but does not clarify that the cache update/invalidation must happen after the DB write completes successfully. This could confuse beginners about the correct order and its importance for consistency.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 2,
      "defect": "The explanation of write-through failure modes is a bit unclear: it suggests that if the cache fails, the DB might be updated but not the cache, but does not clarify the implications (e.g., subsequent reads may see stale data, or the system may need to retry). This could leave advanced learners with an incomplete understanding of the risk.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 3,
      "defect": "The 'two hardest problems' joke is a common trope, but it may be unclear or distracting for beginners who haven't heard it before, and it doesn't add concrete value to the explanation.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 3,
      "defect": "The explanation of TTL pitfalls is clear, but it could be improved by briefly connecting back to the earlier cache-aside pattern, reinforcing that explicit invalidation is part of that approach.",
      "action": "annotated",
      "detail": ""
    },
    {
      "segment_position": 4,
      "defect": "The advanced aside mentions distributed locks and 'serve stale' but does not give a concrete example or a brief explanation of how 'serve stale' works, which could leave advanced learners unclear about the mechanism.",
      "action": "annotated",
      "detail": ""
    }
  ],
  "verdict": "needs_attention"
}
