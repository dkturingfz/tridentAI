"""
模型调用接口 - 统一 LLM 调用层
"""
import os
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class ModelResponse:
    """模型响应"""
    content: str
    usage: Dict[str, int]


class ModelClient:
    """
    模型客户端 - 支持多种 LLM 提供商
    
    当前支持：
    - OpenAI
    - Anthropic
    """
    
    def __init__(self, model_name: str, api_key: str, provider: str = "openai"):
        self.model_name = model_name
        self.api_key = api_key
        self.provider = provider.lower()
        self.mock_mode = not self.api_key  # 无 API Key 时启用模拟模式
        
        if not self.api_key:
            print(f"警告：{provider} API Key 未配置，启用模拟模式")
    
    def generate(
        self, 
        role: str, 
        prompt: str, 
        task: Any = None,
        **kwargs
    ) -> ModelResponse:
        """
        生成模型响应
        
        Args:
            role: 角色 (supervisor/worker)
            prompt: 提示词
            task: 任务对象（可选）
            **kwargs: 其他参数
            
        Returns:
            ModelResponse: 模型响应
        """
        # 模拟模式直接返回模拟响应
        if self.mock_mode:
            return self._mock_response(prompt)
        
        if self.provider == "openai":
            return self._generate_openai(prompt, **kwargs)
        elif self.provider == "anthropic":
            return self._generate_anthropic(prompt, **kwargs)
        else:
            raise ValueError(f"不支持的提供商：{self.provider}")
    
    def _generate_openai(self, prompt: str, **kwargs) -> ModelResponse:
        """OpenAI 调用"""
        try:
            from openai import OpenAI
            client = OpenAI(api_key=self.api_key)
            
            response = client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                **kwargs
            )
            
            return ModelResponse(
                content=response.choices[0].message.content,
                usage={
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens
                }
            )
        except ImportError:
            # 如果没有安装 openai，返回模拟响应
            return self._mock_response(prompt)
        except Exception as e:
            # 调用失败时返回模拟响应
            print(f"OpenAI 调用失败：{e}，使用模拟响应")
            return self._mock_response(prompt)
    
    def _generate_anthropic(self, prompt: str, **kwargs) -> ModelResponse:
        """Anthropic 调用"""
        try:
            from anthropic import Anthropic
            client = Anthropic(api_key=self.api_key)
            
            response = client.messages.create(
                model=self.model_name,
                max_tokens=4096,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                **kwargs
            )
            
            return ModelResponse(
                content=response.content[0].text,
                usage={
                    "prompt_tokens": response.usage.input_tokens,
                    "completion_tokens": response.usage.output_tokens,
                    "total_tokens": response.usage.input_tokens + response.usage.output_tokens
                }
            )
        except ImportError:
            return self._mock_response(prompt)
        except Exception as e:
            print(f"Anthropic 调用失败：{e}，使用模拟响应")
            return self._mock_response(prompt)
    
    def _mock_response(self, prompt: str) -> ModelResponse:
        """模拟响应 - 用于测试或无 API 密钥时"""
        return ModelResponse(
            content="模拟响应内容",
            usage={
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150
            }
        )
