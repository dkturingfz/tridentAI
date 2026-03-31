# AI 互审系统

基于 Supervisor/Worker 模式的自动化代码评审系统

## 功能特性

- 🤖 **三角色架构**: Conductor 调度 + Worker 执行 + Supervisor 评审
- 🧠 **混合调度**: AI 建议 + Python 决策，兼顾智能性和稳定性
- 📦 **验证包机制**: 可复现的验证资源
- 💰 **成本审计**: 完整的 Token 消耗追踪
- ✅ **Pydantic 校验**: 强制结构化输出

## 快速开始

### 1. 安装依赖

```bash
uv sync
```

### 2. 配置 API 密钥

```bash
cp .env.example .env
# 编辑 .env 文件，填入 API 密钥
```

### 3. 运行测试

```bash
uv run pytest src/harness/test_schemas.py -v
```

### 4. 运行系统

```bash
uv run python -m src.main --change-dir openspec/changes/change-001
```

## 项目结构

```
├── src/
│   ├── core/           # 核心模块
│   │   ├── config.py   # 配置管理
│   │   ├── models.py   # 模型调用
│   │   └── orchestrator.py  # 协调器
│   ├── harness/        # 验证工具
│   │   ├── schemas.py  # Pydantic 模型
│   │   ├── validator.py # 验证器
│   │   └── test_schemas.py # 测试
│   └── main.py         # 主入口
├── openspec/           # 变更规范
│   └── changes/        # 变更目录
└── pyproject.toml      # 项目配置
```

## 工作流程

1. **Worker 执行**: 读取任务 → 调用模型 → 生成验证包
2. **Supervisor 评审**: 验证包检查 → 执行脚本 → 生成证据
3. **成本审计**: 记录所有 Token 消耗

## 许可证

MIT
