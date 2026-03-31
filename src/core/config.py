"""
配置管理 - 加载和管理系统配置
"""
import os
from pathlib import Path
from dotenv import load_dotenv


class Config:
    """
    系统配置类
    
    从环境变量和 .env 文件加载配置
    """
    
    def __init__(self, env_file: str = ".env"):
        # 加载 .env 文件
        env_path = Path(env_file)
        if env_path.exists():
            load_dotenv(env_path)
        
        # LLM API 配置
        self.openai_api_key = os.getenv("OPENAI_API_KEY", "")
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY", "")
        
        # 模型配置 - 三叉戟架构
        self.conductor_model = os.getenv("CONDUCTOR_MODEL", "gpt-4o")
        self.worker_model = os.getenv("WORKER_MODEL", "gpt-4o-mini")
        self.supervisor_model = os.getenv("SUPERVISOR_MODEL", "gpt-4o")
        self.conductor_provider = os.getenv("CONDUCTOR_PROVIDER", "openai")
        self.worker_provider = os.getenv("WORKER_PROVIDER", "openai")
        self.supervisor_provider = os.getenv("SUPERVISOR_PROVIDER", "openai")
        
        # 项目配置
        self.project_root = os.getenv("PROJECT_ROOT", ".")
        self.auto_test_dir = os.getenv("AUTO_TEST_DIR", "auto_test_openspec")
        self.openspec_dir = os.getenv("OPENSPEC_DIR", "openspec/changes")
    
    def get_api_key(self, provider: str) -> str:
        """根据提供商获取 API 密钥"""
        if provider.lower() == "openai":
            return self.openai_api_key
        elif provider.lower() == "anthropic":
            return self.anthropic_api_key
        else:
            raise ValueError(f"不支持的提供商：{provider}")
    
    @property
    def changes_dir(self) -> str:
        """获取变更目录路径"""
        return os.path.join(self.project_root, self.openspec_dir)
    
    @property
    def test_dir(self) -> str:
        """获取自动测试目录路径"""
        return os.path.join(self.project_root, self.auto_test_dir)
