# Sarvam spike results

| model | endpoint | tool_call | json_output | parallel_tools |
|---|---|---|---|---|
| sarvam-105b | https://api.sarvam.ai/v1/chat/completions | PASS (round trip ok) | FAIL (4/5 replies parsed) | PASS (2 tool call(s) with parallel_tool_calls=false (informational)) |
| sarvam-105b | https://api.sarvam.ai/v2/chat/completions | PASS (round trip ok) | PASS (5/5 replies parsed) | PASS (1 tool call(s) with parallel_tool_calls=false (informational)) |
| glm5.3 | https://api.sarvam.ai/v2/chat/completions | PASS (round trip ok) | PASS (5/5 replies parsed) | PASS (1 tool call(s) with parallel_tool_calls=false (informational)) |
| gemma4 | https://api.sarvam.ai/v2/chat/completions | PASS (round trip ok) | PASS (5/5 replies parsed) | PASS (1 tool call(s) with parallel_tool_calls=false (informational)) |
| qwen38-27b | https://api.sarvam.ai/v2/chat/completions | FAIL (HTTPStatusError: Client error '400 Bad Request' for url 'https://api.sarvam.ai/v2/chat/completions'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/400) | PASS (5/5 replies parsed) | PASS (1 tool call(s) with parallel_tool_calls=false (informational)) |
| kimi-k3.1-pro | https://api.sarvam.ai/v2/chat/completions | FAIL (HTTPStatusError: Client error '400 Bad Request' for url 'https://api.sarvam.ai/v2/chat/completions'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/400) | FAIL (HTTPStatusError: Client error '400 Bad Request' for url 'https://api.sarvam.ai/v2/chat/completions'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/400) | PASS (informational, errored: HTTPStatusError: Client error '400 Bad Request' for url 'https://api.sarvam.ai/v2/chat/completions'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/400) |

Auth header that worked per endpoint:

- https://api.sarvam.ai/v1/chat/completions: `api-subscription-key`
- https://api.sarvam.ai/v2/chat/completions: `api-subscription-key`
