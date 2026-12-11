# V3 architectural decisions

- Pin the browser job to Ubuntu 24.04. Keep the remaining runner policies unchanged.
- Compare causal feature sets under the same seed, split and validation quantile. The benchmark reports the raw dataset fingerprint so feature comparisons can be paired.
- Keep the temporal features experimental. The pilot series were previously examined and are unsuitable as a fresh promotion holdout.
