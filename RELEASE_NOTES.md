# Doubao Say 1.14.0

## English

- Linux personal vocabulary now supports optional pronunciation readings (`Term | reading`) used locally for phonetic matching, while keeping only standard spellings in Volcengine ASR hotword requests.
- Unified weighted phonetic scoring matches marked names across English near-spellings, consonant abbreviations, mixed Chinese/English syllables, and full-Chinese transliterations without hardcoded domain keyword blacklists.
- Chinese vocabulary ranking now uses ICU `uconv` lexical tones and bounded, directional preferences learned only from explicitly confirmed corrections; forgetting a correction removes its effect immediately.
- Polishing receives aligned candidate pairs for per-clause disambiguation, guards against partial mixed-script replacements, uses `temperature=0` for consistent edits, and adds an opt-in 5-minute `polish-trace` metadata diagnostic marker that never logs transcripts or secrets.
- Added a 73-case synthetic offline/live pronunciation and disambiguation A/B evaluation suite under `tests/manual/pronunciation_eval.py`.
- Verify downloads against SHA256SUMS. Live microphone, physical-key, and account checks remain separate manual acceptance steps.

---

## 简体中文

- Linux 个人词汇支持可选读音标注（`词条 | 读音`），仅在本机用于近音检索，发送给火山引擎的热词请求只包含标准拼写。
- 统一的加权音素打分支持英文近拼、辅音缩写、中英混读和全中文音译专名匹配，不再依赖硬编码的领域关键词黑名单。
- 中文词汇排序结合 ICU `uconv` 字典声调，并仅从用户主动确认的纠错中有限度地定向学习发音偏好；删除纠错后立即失效。
- 润色请求携带对齐的原文片段与候选对照，支持同一词在多处出现时按分句独立二选一，新增中英混拼残缺改写守卫、将默认采样温度调整为 `temperature=0`，并提供默认关闭的 5 分钟 `polish-trace` 脱敏诊断开关（绝不记录转写原文或密钥）。
- 在 `tests/manual/pronunciation_eval.py` 新增 73 条合成离线/在线读音检索与语境消歧 A/B 评测套件。
- 下载后请核对 SHA256SUMS。真实麦克风、物理按键和账号流程仍需单独人工验收。
