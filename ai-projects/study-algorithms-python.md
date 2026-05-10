# Chapter 8: Algorithms and Data Structures in Python

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Recognize which of the seven core algorithmic patterns applies to a given problem.
2. Implement each pattern in clean, idiomatic Python from memory within 25 minutes.
3. State time and space complexity for each pattern and justify the analysis.
4. Build an LRU Cache from scratch using a doubly linked list and hash map.
5. Apply a systematic problem-solving process that communicates intent, tests edge cases, and verifies complexity.

---

## 8.1 Introduction

Coding assessments for AI engineering roles evaluate two things simultaneously: technical problem-solving ability and communication of intent. Writing correct code is necessary but not sufficient. The engineer must also demonstrate they understand *why* the chosen approach is correct, what the alternatives were, and what the tradeoffs are.

This chapter covers seven canonical patterns that account for the majority of problems encountered in technical interviews. Each pattern is presented with a reusable implementation template, the class of problems it addresses, and its failure modes. The chapter concludes with a systematic problem-solving script applicable to any unfamiliar problem.

> **Assessment constraints:** 25 minutes per problem. Write correct, runnable Python — not pseudocode. State time and space complexity before the interviewer asks. Test at least one edge case before declaring completion.

---

## 8.2 Pattern 1 — Sliding Window

### 8.2.1 When to Apply

Contiguous subarray or substring problems: find the maximum/minimum/longest/shortest window satisfying a given condition.

**Signal phrases:** "contiguous subarray," "substring," "window of size K," "without repeating characters."

### 8.2.2 Fixed Window Template

```python
def max_sum_subarray(arr: list[int], k: int) -> int:
    """Maximum sum of any contiguous subarray of length k. O(n) time, O(1) space."""
    window_sum = sum(arr[:k])
    max_sum = window_sum

    for i in range(k, len(arr)):
        window_sum += arr[i] - arr[i - k]   # slide: add right, remove left
        max_sum = max(max_sum, window_sum)

    return max_sum
```

### 8.2.3 Variable Window Template

```python
def longest_without_repeating(s: str) -> int:
    """Longest substring without repeating characters. O(n) time, O(k) space.
    LC 3.
    """
    left = 0
    char_count: dict[str, int] = {}
    result = 0

    for right in range(len(s)):
        char_count[s[right]] = char_count.get(s[right], 0) + 1

        while char_count[s[right]] > 1:          # contract: window violates condition
            char_count[s[left]] -= 1
            if char_count[s[left]] == 0:
                del char_count[s[left]]
            left += 1

        result = max(result, right - left + 1)

    return result
```

**Complexity:** O(n) time — each character is added and removed from the window at most once. O(k) space where k is the character set size.

**Target problems:** LC 3, 76, 239.

---

## 8.3 Pattern 2 — Two Pointers

### 8.3.1 When to Apply

Sorted array problems: finding pairs or triplets with a sum target, palindrome checking, partitioning.

**Signal phrases:** "sorted array," "pair with target sum," "palindrome," "remove duplicates in-place."

### 8.3.2 Two-Sum Sorted

```python
def two_sum_sorted(nums: list[int], target: int) -> list[int]:
    """Two pointers on sorted array. O(n) time, O(1) space."""
    l, r = 0, len(nums) - 1
    while l < r:
        s = nums[l] + nums[r]
        if s == target:
            return [l, r]
        elif s < target:
            l += 1
        else:
            r -= 1
    return []
```

### 8.3.3 Three-Sum

```python
def three_sum(nums: list[int]) -> list[list[int]]:
    """Find all unique triplets summing to zero. O(n²) time, O(n) space.
    LC 15.
    """
    nums.sort()
    result = []

    for i in range(len(nums) - 2):
        if i > 0 and nums[i] == nums[i - 1]:   # skip duplicates at outer level
            continue

        l, r = i + 1, len(nums) - 1
        while l < r:
            s = nums[i] + nums[l] + nums[r]
            if s == 0:
                result.append([nums[i], nums[l], nums[r]])
                while l < r and nums[l] == nums[l + 1]: l += 1
                while l < r and nums[r] == nums[r - 1]: r -= 1
                l += 1; r -= 1
            elif s < 0:
                l += 1
            else:
                r -= 1

    return result
```

**Target problems:** LC 15, 11, 42.

---

## 8.4 Pattern 3 — Breadth-First Search (BFS)

### 8.4.1 When to Apply

Shortest path in unweighted graphs, level-order traversal, spreading from a source, minimum steps to reach a state.

**Signal phrases:** "shortest path," "minimum steps," "level by level," "spreading."

### 8.4.2 Graph BFS

```python
from collections import deque

def bfs_shortest_path(graph: dict, start, end) -> int:
    """Shortest path (edge count) in an unweighted graph. O(V + E)."""
    if start == end:
        return 0

    visited = {start}
    queue = deque([(start, 0)])

    while queue:
        node, dist = queue.popleft()
        for neighbor in graph[node]:
            if neighbor == end:
                return dist + 1
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, dist + 1))

    return -1   # unreachable
```

### 8.4.3 Grid BFS

```python
def bfs_grid(grid: list[list[str]], start_r: int, start_c: int) -> set:
    """BFS over a 2D grid (island expansion, region flood-fill). O(rows × cols)."""
    rows, cols = len(grid), len(grid[0])
    visited = {(start_r, start_c)}
    queue = deque([(start_r, start_c)])

    while queue:
        r, c = queue.popleft()
        for dr, dc in [(0,1),(0,-1),(1,0),(-1,0)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited:
                if grid[nr][nc] == '1':
                    visited.add((nr, nc))
                    queue.append((nr, nc))

    return visited
```

**Target problems:** LC 200, 102, 127, 994.

---

## 8.5 Pattern 4 — Depth-First Search (DFS)

### 8.5.1 When to Apply

Path existence, connected components, cycle detection in graphs, topological sort, tree problems.

**Signal phrases:** "path exists," "connected components," "cycle," "topological order," "number of islands."

### 8.5.2 Iterative DFS (avoids recursion stack overflow on large graphs)

```python
def dfs_iterative(graph: dict, start) -> set:
    visited = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node not in visited:
            visited.add(node)
            for neighbor in graph[node]:
                if neighbor not in visited:
                    stack.append(neighbor)
    return visited
```

### 8.5.3 Cycle Detection in Directed Graph

```python
def has_cycle(num_nodes: int, edges: list[tuple]) -> bool:
    """DFS-based cycle detection. O(V + E). LC 207."""
    graph = {i: [] for i in range(num_nodes)}
    for u, v in edges:
        graph[u].append(v)

    # 0 = unvisited, 1 = in current DFS path, 2 = fully explored
    state = [0] * num_nodes

    def dfs(node: int) -> bool:
        if state[node] == 1: return True    # back edge → cycle
        if state[node] == 2: return False   # already explored, no cycle here

        state[node] = 1
        for neighbor in graph[node]:
            if dfs(neighbor): return True
        state[node] = 2
        return False

    return any(dfs(i) for i in range(num_nodes) if state[i] == 0)
```

### 8.5.4 Topological Sort (Kahn's Algorithm — BFS-based)

```python
def topological_sort(num_nodes: int, edges: list[tuple]) -> list[int]:
    """Kahn's algorithm. Returns empty list if cycle exists. O(V + E). LC 210."""
    graph = {i: [] for i in range(num_nodes)}
    in_degree = [0] * num_nodes

    for u, v in edges:
        graph[u].append(v)
        in_degree[v] += 1

    queue = deque(i for i in range(num_nodes) if in_degree[i] == 0)
    order = []

    while queue:
        node = queue.popleft()
        order.append(node)
        for neighbor in graph[node]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    return order if len(order) == num_nodes else []   # empty = cycle exists
```

**Target problems:** LC 207, 210, 133, 695.

---

## 8.6 Pattern 5 — Heap / Priority Queue

### 8.6.1 When to Apply

Top-K elements, K smallest/largest, merging K sorted structures, scheduling problems with priority.

**Signal phrases:** "top K," "K largest," "K smallest," "merge K sorted," "stream median."

```python
import heapq

def top_k_frequent(nums: list[int], k: int) -> list[int]:
    """O(n log k) time. LC 347."""
    count: dict[int, int] = {}
    for n in nums:
        count[n] = count.get(n, 0) + 1

    heap: list[tuple] = []
    for num, freq in count.items():
        heapq.heappush(heap, (freq, num))
        if len(heap) > k:
            heapq.heappop(heap)   # remove least frequent when over limit

    return [num for _, num in heap]


def merge_k_sorted(lists: list[list[int]]) -> list[int]:
    """O(n log k) where n = total elements, k = number of lists. LC 23."""
    heap: list[tuple] = []
    for i, lst in enumerate(lists):
        if lst:
            heapq.heappush(heap, (lst[0], i, 0))

    result = []
    while heap:
        val, li, ei = heapq.heappop(heap)
        result.append(val)
        if ei + 1 < len(lists[li]):
            heapq.heappush(heap, (lists[li][ei + 1], li, ei + 1))

    return result
```

> **Max-heap idiom in Python:** Python's `heapq` is a min-heap. For max-heap behavior, negate all values before pushing and negate again on pop.

**Target problems:** LC 347, 23, 295, 703.

---

## 8.7 Pattern 6 — Dynamic Programming

### 8.7.1 Framework for Designing a DP Solution

1. **Define `dp[i]`** — what does it represent?
2. **Find the recurrence** — how does `dp[i]` depend on smaller subproblems?
3. **Set base cases** — what are the smallest valid values?
4. **Determine iteration order** — ensure dependencies are computed before they are needed.

### 8.7.2 Core Examples

```python
def coin_change(coins: list[int], amount: int) -> int:
    """Minimum coins to make amount. O(amount × len(coins)) time. LC 322."""
    dp = [float('inf')] * (amount + 1)
    dp[0] = 0
    for i in range(1, amount + 1):
        for coin in coins:
            if coin <= i:
                dp[i] = min(dp[i], dp[i - coin] + 1)
    return dp[amount] if dp[amount] != float('inf') else -1


def longest_common_subsequence(s1: str, s2: str) -> int:
    """O(m × n) time and space. LC 1143."""
    m, n = len(s1), len(s2)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if s1[i - 1] == s2[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[m][n]


def word_break(s: str, wordDict: list[str]) -> bool:
    """Can s be segmented into words from wordDict? O(n²). LC 139."""
    word_set = set(wordDict)
    dp = [False] * (len(s) + 1)
    dp[0] = True
    for i in range(1, len(s) + 1):
        for j in range(i):
            if dp[j] and s[j:i] in word_set:
                dp[i] = True
                break
    return dp[len(s)]
```

**Memoization template (top-down DP):**
```python
from functools import lru_cache

@lru_cache(maxsize=None)
def fib(n: int) -> int:
    if n < 2: return n
    return fib(n - 1) + fib(n - 2)
```

**Target problems:** LC 322, 1143, 139, 300, 72.

---

## 8.8 Pattern 7 — HashMap / Frequency Counter

The most frequently tested pattern in practice.

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    """O(n) time. LC 1."""
    seen: dict[int, int] = {}
    for i, n in enumerate(nums):
        diff = target - n
        if diff in seen:
            return [seen[diff], i]
        seen[n] = i
    return []


def group_anagrams(strs: list[str]) -> list[list[str]]:
    """O(n × k log k) where k = max string length. LC 49."""
    from collections import defaultdict
    groups: dict = defaultdict(list)
    for s in strs:
        groups[tuple(sorted(s))].append(s)   # canonical anagram key
    return list(groups.values())


def longest_consecutive_sequence(nums: list[int]) -> int:
    """O(n) time. LC 128."""
    num_set = set(nums)
    best = 0
    for n in num_set:
        if n - 1 not in num_set:             # start a sequence only at its beginning
            curr, length = n, 1
            while curr + 1 in num_set:
                curr += 1
                length += 1
            best = max(best, length)
    return best
```

**Target problems:** LC 1, 49, 128, 146.

---

## 8.9 Case Study — LRU Cache

The LRU Cache appears regularly in technical assessments. It combines a hash map (O(1) lookup) with a doubly linked list (O(1) move-to-front and eviction).

**Figure 8.1 — LRU Cache Internal Structure**

```
HashMap:           Doubly Linked List (most recent ← → least recent):
key → Node
                   HEAD ↔ [key=3, val=30] ↔ [key=1, val=10] ↔ TAIL
                   (sentinels never removed)
```

```python
class LRUCache:
    class _Node:
        def __init__(self, key: int = 0, val: int = 0):
            self.key = key
            self.val = val
            self.prev = self.next = None

    def __init__(self, capacity: int):
        self.cap = capacity
        self.cache: dict[int, LRUCache._Node] = {}
        self.head = self._Node()   # sentinel head (most recent end)
        self.tail = self._Node()   # sentinel tail (least recent end)
        self.head.next = self.tail
        self.tail.prev = self.head

    def _remove(self, node: '_Node') -> None:
        node.prev.next = node.next
        node.next.prev = node.prev

    def _insert_front(self, node: '_Node') -> None:
        node.next = self.head.next
        node.prev = self.head
        self.head.next.prev = node
        self.head.next = node

    def get(self, key: int) -> int:
        if key not in self.cache:
            return -1
        node = self.cache[key]
        self._remove(node)
        self._insert_front(node)
        return node.val

    def put(self, key: int, value: int) -> None:
        if key in self.cache:
            self._remove(self.cache[key])
        node = self._Node(key, value)
        self._insert_front(node)
        self.cache[key] = node
        if len(self.cache) > self.cap:
            lru = self.tail.prev
            self._remove(lru)
            del self.cache[lru.key]
```

**Complexity:** O(1) for both `get` and `put`.

---

## 8.10 Python Standard Library — Interview Reference

```python
from collections import defaultdict, Counter, deque

# defaultdict: no KeyError on first access
d = defaultdict(list)
d["key"].append(1)           # works without initializing "key"

# Counter: frequency map
c = Counter("mississippi")   # {'s': 4, 'i': 4, 'p': 2, 'm': 1}
c.most_common(2)             # [('s', 4), ('i', 4)]

# deque: O(1) popleft for BFS
q = deque([1, 2, 3])
q.appendleft(0)              # O(1)
q.popleft()                  # O(1) — critical for BFS performance

import heapq
heapq.heapify(lst)           # in-place min-heap
heapq.heappush(lst, val)
val = heapq.heappop(lst)
heapq.heapreplace(lst, val)  # pop and push in one operation

import bisect
bisect.bisect_left(sorted_list, x)    # leftmost insertion index for x
bisect.bisect_right(sorted_list, x)   # rightmost insertion index for x
bisect.insort(sorted_list, x)         # insert maintaining sorted order

# sorting with compound key
sorted(words, key=lambda w: (len(w), w))         # by length, then lexicographic
items.sort(key=lambda x: x.priority, reverse=True)

# infinity
float('inf')   # works in min(), max(), and comparisons
```

---

## 8.11 Problem-Solving Process Script

Apply this script on every new problem:

1. **Restate the problem:** "Let me make sure I understand — we need to find..."
2. **Clarify constraints:** "Are the values guaranteed to be unique? Can the array be empty? Is it sorted?"
3. **State the brute force:** "The naive approach would be O(n²) by checking all pairs..."
4. **Identify the pattern:** "We can do better. I'm seeing [pattern] because [specific structural property]."
5. **Write the code.** Narrate variable names and key decisions.
6. **Trace through an example:** Walk through the happy-path case explicitly.
7. **Check edge cases:** Empty input, single element, all same values, maximum size.
8. **State complexity:** "Time: O(...) because... Space: O(...) because..."

---

## 8.12 Target Problem List

**Table 8.1 — Prioritized Study Problems**

| Problem | LeetCode # | Pattern | Priority |
|---------|-----------|---------|----------|
| Two Sum | 1 | HashMap | Essential |
| Longest Substring Without Repeating | 3 | Sliding window | Essential |
| 3Sum | 15 | Two pointers | Essential |
| Binary Tree Level Order Traversal | 102 | BFS | Essential |
| Number of Islands | 200 | BFS / DFS | Essential |
| Course Schedule | 207 | DFS / topo sort | Essential |
| Coin Change | 322 | DP | Essential |
| LRU Cache | 146 | HashMap + DLL | Essential |
| Merge K Sorted Lists | 23 | Heap | Essential |
| Best Time to Buy/Sell Stock | 121 | Sliding window | Essential |
| Top K Frequent Elements | 347 | Heap | High |
| Longest Common Subsequence | 1143 | DP | High |
| Word Break | 139 | DP | High |
| Minimum Window Substring | 76 | Sliding window | High |
| Clone Graph | 133 | DFS | High |
| Trapping Rain Water | 42 | Two pointers | Medium |
| Word Ladder | 127 | BFS | Medium |
| Find Median from Data Stream | 295 | Two heaps | Medium |
| Longest Increasing Subsequence | 300 | DP | Medium |
| Rotting Oranges | 994 | BFS | Medium |

---

## 8.13 Key Terms

| Term | Definition |
|------|-----------|
| **Sliding window** | A technique that maintains a moving subarray boundary, expanding right and contracting left |
| **Two pointers** | A technique using two indices traversing a data structure from opposite ends or at different speeds |
| **BFS** | Breadth-First Search: graph traversal that explores all neighbors before descending |
| **DFS** | Depth-First Search: graph traversal that descends as far as possible before backtracking |
| **Topological sort** | A linear ordering of a DAG's vertices such that every edge points from earlier to later |
| **Min-heap** | A complete binary tree where the parent is smaller than or equal to both children |
| **Dynamic programming** | An optimization technique that solves subproblems once, storing results to avoid redundant computation |
| **Memoization** | Top-down DP: caching function call results to avoid recomputation |
| **LRU Cache** | A cache that evicts the least recently used item when capacity is exceeded |
| **Amortized complexity** | Average time per operation over a sequence, even when individual operations vary |
| **Time complexity** | Growth rate of computation time as input size increases |
| **Space complexity** | Growth rate of memory usage as input size increases |

---

## 8.14 Summary

Seven patterns — Sliding Window, Two Pointers, BFS, DFS, Heap, Dynamic Programming, and HashMap — cover the majority of coding interview problems encountered in software engineering assessments. Mastery of these patterns means recognizing which structural property of a problem maps to which pattern, implementing the template correctly, and communicating the reasoning clearly.

The LRU Cache bridges two patterns (HashMap + doubly linked list) and appears frequently as a standalone problem or as a component in larger system design questions. The Python standard library — `collections`, `heapq`, `bisect`, `functools.lru_cache` — provides critical O(1) and O(log n) primitives that should be used confidently.

---

## 8.15 References

1. Cormen, T. H., Leiserson, C. E., Rivest, R. L., & Stein, C. (2022). **Introduction to Algorithms** (4th ed.). MIT Press.

2. Skiena, S. S. (2020). **The Algorithm Design Manual** (3rd ed.). Springer.

3. Python Software Foundation. (2024). **Python 3 Documentation: collections, heapq, bisect, functools**. https://docs.python.org/3/library/

4. LeetCode. (2024). **LeetCode Problem Set**. https://leetcode.com/problemset/

---

## 8.16 Review Questions

1. Given the array `[2, 1, 5, 1, 3, 2]` and `k = 3`, trace through the fixed sliding window template to find the maximum sum subarray. Show the window contents at each step.

2. An engineer implements the variable sliding window using a `while` loop inside a `for` loop and argues the complexity is O(n²) because of the nested loops. Explain why the actual complexity is O(n).

3. Implement a function that, given a list of words and a target, returns `true` if there exists a pair of words that are anagrams of each other. Specify your pattern choice, the implementation, and the time complexity.

4. Describe the three-color DFS state machine used for cycle detection. Why are three states necessary? What happens if you only use "visited" and "unvisited"?

5. The LRU Cache `put` operation is claimed to be O(1) amortized. Walk through the `put` operation step by step — including eviction — and confirm that each sub-operation is O(1), justifying why the hash map lookup and the doubly linked list pointer updates are both constant time.
