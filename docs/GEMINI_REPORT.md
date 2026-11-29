# Why the Gemini eval failed (28 Nov 2026)

Sources: `eval/eval_run_1.log` (run 1), `eval/eval_run.log` (run 2), `eval/results_gemini_partial.json`, and the cached answers in `.cache/`. Nothing else was used.

## 1. Summary

We ran our 10-case eval on Google Gemini (`gemini-3.8-flash`, free tier) twice.
Most calls failed. Google said the model was overloaded, then that our free daily limit was used up.
The calls that did get through gave correct answers, so the key and our code work.
We stopped using Gemini for the eval and switched to the `claude_code` provider.

## 2. Every Gemini attempt we can find

"Time" is the time the cache file was written. It exists only for successful calls. Seconds per call were **not recorded**.

| Run | Time | Case | Method | Result (each try, in order) | Final error text from Google |
| --- | --- | --- | --- | --- | --- |
| manual | 19:02:31 | lim_rational_inf | ours | OK (line 4) | – |
| 1 | not recorded | lim_rational_inf | baseline | timeout | `The read operation timed out` |
| 1 | 19:13:48 | deriv_product_expand | baseline | 503, 503, OK (line 5) | – |
| 1 | not recorded | deriv_product_expand | ours | 503, 503, 503, timeout | `The read operation timed out` |
| 1 | not recorded | deriv_quotient_order | baseline | 503 ×5 | `This model is currently experiencing high demand. Spikes in demand are usually temporary.` |
| 1 | not recorded | deriv_quotient_order | ours | timeout | `The read operation timed out` |
| 1 | 19:29:16 | lim_poly_minus_inf_sign | baseline | OK (line 3) | – |
| 1 | not recorded | lim_poly_minus_inf_sign | ours | timeout | `The read operation timed out` |
| 1 | not recorded | lim_conjugate_square | baseline | timeout | `The read operation timed out` |
| 1 | not recorded | lim_conjugate_square | ours | 429, 503, other | `[WinError 10054] An existing connection was forcibly closed by the remote host` |
| 1 | not recorded | cases 6–10 (5 cases) | both | other ×10: never reached Google | `getaddrinfo failed` (**our** internet was down) |
| 2 | 19:44:30 | lim_rational_inf | baseline | 429, OK (line 4) | – |
| 2 | not recorded | deriv_product_expand | ours | 429 ×5 | `You exceeded your current quota … limit: 20, model: gemini-3.8-flash, description: Generate content requests per day limit exceeded on Free Tier.` |
| 2 | not recorded | deriv_quotient_order | baseline | 429, 429, then we stopped the run | not recorded |

Earlier manual tests made before the eval were not logged and are not included here. The 19:02:31 answer is included because it is in the cache.

## 3. Totals (requests that reached Google)

- **Sent:** 30 (1 manual + 20 in run 1 + 9 in run 2). A last request in run 2 may have been sent just before we stopped it; its result was not recorded.
- **Succeeded:** 4.
- **Failed:** 26. That is 11 × 503 (overloaded), 9 × 429 (limit), 5 × timeout, and 1 × connection closed by Google.
- **Never sent:** 10 more attempts did not reach Google at all, because our internet was down ("getaddrinfo failed").
- **Time spent waiting:** 235 s of logged retry pauses (140 s in run 1, 95 s in run 2). The time spent waiting on the 5 timeouts was **not recorded**.

## 4. The two causes, with proof

- **Google's server was overloaded.**
  - Google's own error text: "This model is currently experiencing high demand. Spikes in demand are usually temporary."
  - Where: `eval_run_1.log` line 23.
  - The same run also has ten 503 retry lines (lines 9–21 and 32) and timeouts on lines 6, 15, 27 and 33.
- **The free daily limit was reached.**
  - Google's own error text: "Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, **limit: 20**, model: gemini-3.8-flash, description: Generate content requests per day limit exceeded on Free Tier."
  - Where: `results_gemini_partial.json`, case `deriv_product_expand`, method "ours". In `eval_run.log` the same message is shortened on line 14, and the 429 retries are on lines 6, 10–13 and 17–18.
  - Run 1 alone sent 20 requests, and failed requests seem to count toward the limit.

## 5. Proof that the key and code work

- **Case `lim_rational_inf` (ours):** Gemini found line 4, the correct line, with a short hint in French (cached at 19:02:31). Seconds taken: not recorded.
- **Other successful answers:** the baseline found the correct line in `deriv_product_expand` (line 5), `lim_poly_minus_inf_sign` (line 3) and `lim_rational_inf` (line 4).

## 6. What we changed

- **Model:** switched to `gemini-3.8-flash`. Google had said `gemini-2.5-flash` "is no longer available to new users" (manual test, not logged).
- **Thinking effort:** set to low.
- **Retries:** we now wait and retry on 503 and 429, and give up after 5 tries.
- **Timeout:** now 90 s per call, with no retry after a timeout.
- **Failed calls:** recorded as errors. The run keeps going.
- **New provider:** `claude_code`. Measured speed: **6.6 s** for one analysis call, which found the correct line (4) on `lim_rational_inf`.

## 7. Conclusion

The failures were on Google's side, not in our code. Google returned "high demand" and then "20 requests per day limit exceeded" errors, while every request that got through was answered correctly. The only problem on our side was a short internet outage, which affected cases 6–10 of run 1.
