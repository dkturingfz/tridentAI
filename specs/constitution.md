# AI 互审系统项目宪法

## 核心原则
1. **监督者/工人分离**：评审者与执行者必须为不同模型实例
2. **验证包强制**：所有任务产出必须包含可复现的 Validation Bundle
3. **证据链完整**：无证据不验收，无验收不归档

## 角色定义
- **Supervisor (监督者)**：唯一有权更新 `feature_list.json` 状态、写入 `EVIDENCE` 结论
- **Worker (工人)**：仅可产出代码包与验证资源，禁止声明 PASS/FAIL

## 禁止行为
- 工人不得修改 `feature_list.json`
- 工人不得勾选 `tasks.md` 复选框
- 任何模型不得跳过 Pydantic 校验直接输出
