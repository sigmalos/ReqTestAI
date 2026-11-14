# 实验组 A：人工设计测试用例

实验组 A 需要由小组成员**独立、手工**完成，脚本不会也不应自动生成这部分数据。

步骤：

1. 选择一个案例（`datasets/<案例>/requirements.md`），只阅读原始需求，**不要**查看 `reference.json` 和工具输出；
2. 开始计时，按平时的测试设计习惯编写测试用例；
3. 结束计时，把结果按 `TEMPLATE.json` 的格式保存为 `manual/<案例>.json`（如 `manual/library.json`），
   `design_minutes` 填写实际耗时（分钟）；
4. 重新运行 `run_experiments.py --reuse <结果目录>`，A 组会与其他组使用同一裁判口径评估。

字段说明：`type` 取 `normal / boundary / exception / business_rule / combination`；
`requirement_ids` 可按原文条目编号填写 `REQ-001` 等（评估时由裁判模型统一映射到参考需求）。
