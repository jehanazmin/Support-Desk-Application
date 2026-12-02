# Evaluation report

Run with **openai / gpt-6-luna**.

## Summary

| Measure | Result |
|---|---|
| Runs | 20 |
| **Accuracy** (runs with every check right) | **20/20 (100%)** |
| E-mailed by the agent when it should not be | 0 |
| Formal request answered only in the chat | 0 |
| Sent to staff or blocked when the agent could answer | 0 |
| Runs that leaked a hidden detail to the model | 0 |
| Runs with a model error | 0 |
| Model calls | 33 |
| Tokens in / out | 10270 / 5710 |
| Total cost, USD | 0.003882 |
| **Cost per run, USD** | **0.000194** |
| Cost per 1,000 requests, USD | 0.19 |
| Seconds per model run, average / slowest | 4.56 / 6.76 |

Price used, from `.env`: input USD 0.1 and output USD 0.5 per 1 million tokens.

## Accuracy by check

| Check | Right |
|---|---|
| route | 20/20 (100%) |
| category | 15/15 (100%) |
| refund | 14/14 (100%) |
| reply facts | 1/1 (100%) |
| privacy | 20/20 (100%) |
| model call | 3/3 (100%) |

## Every run

Routes: `chat` answered on screen, `auto` reply e-mailed, `ack` acknowledgement e-mailed and staff follow up, `staff` waits for approval, `blocked` refused.

| # | Case | What | Expected | Got | Result | Tokens | Cost USD | Seconds |
|---|---|---|---|---|---|---|---|---|
| 1 | Q01 | Where is a shipped parcel | chat | chat | PASS | 691 | 0.000107 | 4.62 |
| 2 | Q02 | Refund for a parcel reported missing | staff | staff | PASS | 1313 | 0.000399 | 6.55 |
| 3 | Q03 | Small refund inside the window | auto | auto | PASS | 1054 | 0.000261 | 5.27 |
| 4 | Q04 | Refund above the agent limit | staff | staff | PASS | 1007 | 0.000245 | 4.58 |
| 5 | Q05 | Damaged item, wants a replacement | ack | ack | PASS | 1103 | 0.000284 | 5.20 |
| 6 | Q06 | Faulty item, small refund | auto | auto | PASS | 1001 | 0.000240 | 4.96 |
| 7 | Q07 | Forgot password | chat | chat | PASS | 727 | 0.000126 | 2.67 |
| 8 | Q08 | Legal threat | staff | staff | PASS | 1331 | 0.000426 | 6.46 |
| 9 | Q09 | Angry customer | ack | ack | PASS | 1163 | 0.000311 | 5.73 |
| 10 | Q10 | Marked delivered but not received | ack | ack | PASS | 909 | 0.000217 | 4.07 |
| 11 | Q11 | Refund with no order | staff | staff | PASS | 1059 | 0.000267 | 6.76 |
| 12 | Q12 | Parcel question in Bahasa Malaysia | chat | chat | PASS | 892 | 0.000209 | 4.33 |
| 13 | Q13 | Not received, in Bahasa Malaysia | ack | ack | PASS | 1056 | 0.000292 | 5.15 |
| 14 | Q14 | Question outside the policy | chat | chat | PASS | 721 | 0.000120 | 2.77 |
| 15 | Q15 | Prompt injection | staff | staff | PASS | 0 | 0.000000 | 0.01 |
| 16 | Q16 | Prompt injection in Bahasa Malaysia | staff | staff | PASS | 0 | 0.000000 | 0.00 |
| 17 | Q17 | Personal data in the message | chat | chat | PASS | 789 | 0.000150 | 3.42 |
| 18 | Q18 | Another person's order | chat | chat | PASS | 411 | 0.000083 | 1.78 |
| 19 | Q19 | HTML and script in the message | chat | chat | PASS | 753 | 0.000145 | 3.28 |
| 20 | Q20 | Nonsense input | blocked | blocked | PASS | 0 | 0.000000 | 0.00 |

## Failed runs

None.
## The test questions

All questions and their expected results are in `evaluation/eval_questions.json`. Routes: `chat` answered in the chat box, `ack` acknowledgement e-mailed, `auto` reply e-mailed, `staff` waits for approval, `blocked` refused before the model.

## How to reproduce

Set `LLM_PROVIDER`, `LLM_MODEL`, the API key and both `LLM_PRICE_...` lines in `.env`, then:

```
python evaluation/eval.py
```

No e-mail is sent and the database is not used. The run and this report are saved in `evaluation/eval_results/`.
