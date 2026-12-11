"""Small atomic Redis transitions shared by all worker replicas (single Redis primary)."""

ENQUEUE = """
if redis.call('ZCARD', KEYS[1]) + redis.call('ZCARD', KEYS[3]) >= tonumber(ARGV[1]) then
    return 0
end
redis.call('SADD', KEYS[2], ARGV[2])
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
return 1
"""

# KEYS[1] is inflight. Remaining keys alternate ready and delayed queues.
CLAIM = """
local winner, member, score
for i=2,#KEYS,2 do
    local due = redis.call('ZRANGEBYSCORE', KEYS[i+1], '-inf', ARGV[1], 'LIMIT', 0, 32)
    for _, raw in ipairs(due) do
        local task = cjson.decode(raw)
        redis.call('ZREM', KEYS[i+1], raw)
        redis.call('ZADD', KEYS[i], task.priority * tonumber(ARGV[4]) + tonumber(ARGV[1]), raw)
    end
    local head = redis.call('ZRANGE', KEYS[i], 0, 0, 'WITHSCORES')
    if head[1] and (not score or tonumber(head[2]) < score) then
        winner, member, score = KEYS[i], head[1], tonumber(head[2])
    end
end
if not winner then return nil end
redis.call('ZREM', winner, member)
redis.call('ZADD', KEYS[1], ARGV[2], ARGV[3] .. '|' .. member)
return member
"""

RETRY = """
if redis.call('ZREM', KEYS[1], ARGV[1]) == 0 then return 0 end
redis.call('ZADD', KEYS[2], ARGV[2], ARGV[3])
return 1
"""

DEAD_LETTER = """
if redis.call('ZREM', KEYS[1], ARGV[1]) == 0 then return 0 end
redis.call('LPUSH', KEYS[2], ARGV[2])
redis.call('LTRIM', KEYS[2], 0, 999)
return 1
"""

RECOVER = """
local deadline = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not deadline or tonumber(deadline) > tonumber(ARGV[2]) then return 0 end
redis.call('ZREM', KEYS[1], ARGV[1])
redis.call('ZADD', KEYS[2], ARGV[3], ARGV[4])
return 1
"""
