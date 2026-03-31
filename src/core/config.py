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
        
        # 存储所有提供商配置以便动态获取
        self._providers = {
            "conductor": self.conductor_provider,
            "worker": self.worker_provider,
            "supervisor": self.supervisor_provider,
        }
        
        # 项目配置
        self.project_root = os.getenv("PROJECT_ROOT", ".")
        self.auto_test_dir = os.getenv("AUTO_TEST_DIR", "auto_test_openspec")
        self.openspec_dir = os.getenv("OPENSPEC_DIR", "openspec/changes")
        self._output_dir = os.getenv("OUTPUT_DIR", "output")
    
    def get_api_key(self, provider: str) -> str:
        """根据提供商获取 API 密钥"""
        provider_lower = provider.lower()
        if provider_lower == "openai":
            return self.openai_api_key
        elif provider_lower == "anthropic":
            return self.anthropic_api_key
        else:
            # 支持其他提供商，返回空字符串由 ModelClient 处理模拟模式
            print(f"警告：未知提供商 {provider}，将使用模拟模式")
            return ""
    
    def get_provider_for_role(self, role: str) -> str:
        """根据角色获取提供商"""
        role_lower = role.lower()
        if role_lower in self._providers:
            return self._providers[role_lower]
        # 默认返回 openai
        return "openai"
    
    @property
    def changes_dir(self) -> str:
        """获取变更目录路径"""
        return os.path.join(self.project_root, self.openspec_dir)
    
    @property
    def test_dir(self) -> str:
        """获取自动测试目录路径"""
        return os.path.join(self.project_root, self.auto_test_dir)
    
    @property
    def output_dir(self) -> str:
        """获取输出目录路径"""
        return os.path.join(self.project_root, self._output_dir)
