"""
Core 模块 - 核心功能

包含：
- Config: 配置管理
- ModelClient: 模型调用接口
- Orchestrator: 核心协调器（三叉戟架构）
"""

from .config import Config
from .models import ModelClient, ModelResponse
from .orchestrator import Orchestrator, Conductor, Worker, Supervisor

__all__ = [
    "Config",
    "ModelClient",
    "ModelResponse",
    "Orchestrator",
    "Conductor",
    "Worker",
    "Supervisor",
]
