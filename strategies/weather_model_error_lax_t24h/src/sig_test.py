import numpy as np
from scipy import stats

n = 1688
wins = int(0.2103 * n)
market_prob = 0.2174

p_val = stats.binomtest(wins, n, market_prob, alternative="less").pvalue
print("Binomial test (is hit rate < market price?):")
print(f"  N = {n}, wins = {wins}, hit_rate = {wins/n:.4f}, market = {market_prob:.4f}")
print(f"  p-value = {p_val:.4f}")
print(f"  Significant at 5%%: {'YES' if p_val < 0.05 else 'NO'}")

se = np.sqrt((wins/n) * (1 - wins/n) / n)
ci_low = wins/n - 1.96*se
ci_hi = wins/n + 1.96*se
print(f"  95%% CI for true hit rate: [{ci_low:.4f}, {ci_hi:.4f}]")

in_ci = ci_low <= market_prob <= ci_hi
print(f"  Market price {market_prob:.4f} inside CI: {in_ci}")
if in_ci:
    print("  --> Edge is NOT statistically significant")
else:
    print("  --> Edge IS statistically significant")

z = 1.96
p = 0.21
margin = 0.007
n_needed = (z**2 * p * (1-p)) / margin**2
print(f"\n  Trades needed to confirm 0.7pp edge at 95%%: {n_needed:.0f}")
print(f"  We have: {n}")
print(f"  Shortfall: {n_needed - n:.0f} more trades needed")

