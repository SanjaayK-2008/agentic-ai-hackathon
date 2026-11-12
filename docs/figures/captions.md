# Figure Captions

## retrieval_ablation.png
Hybrid+rerank retrieval achieves Hit@3=0.95 and MRR=0.8821 on 20 tasks from the own corpus, outperforming pure vector and hybrid baselines. Source: knowledge/eval/results.json.

## router_tradeoff.png
At threshold current, the router sends 48.33% of queries to the small model with only 10.34% hard tasks misclassified. Source: knowledge/router/eval.json.

## cost_comparison.png
Guarded routing achieves a minimum cost of $0.3701 USD vs baseline $0.6840 USD at threshold current. Source: knowledge/router/eval.json.
