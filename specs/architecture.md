# 系统架构文档

## 目录结构
```
├── specs/                      # 规约文档
├── src/
│   ├── harness/                # 数据校验层
│   │   ├── schemas.py          # Pydantic 模型定义
│   │   └── validator.py        # 校验执行器
│   └── core/                   # 核心逻辑
├── auto_test_openspec/         # 验证包存储 (运行时生成)
└── openspec/
    └── changes/
        └── <change-id>/
            ├── tasks.md
            ├── feature_list.json
            └── progress.txt
```

## 数据流
1. Worker 生成 Validation Bundle → 2. Pydantic 校验 → 3. Supervisor 执行验证 → 4. 写入 Evidence
