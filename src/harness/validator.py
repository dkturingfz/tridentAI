from pydantic import ValidationError
from typing import Type, TypeVar, Generic
from .schemas import ValidationBundle, ReviewEvidence

T = TypeVar('T')


class HarnessValidator:
    """Pydantic Harness 验证器 - 强制所有输出通过校验"""
    
    @staticmethod
    def validate(model_class: Type[T], data: dict) -> T:
        """
        强制通过 .model_validate() 校验，禁止非结构化输出
        
        Args:
            model_class: Pydantic 模型类
            data: 待校验数据
            
        Returns:
            校验通过的模型实例
            
        Raises:
            ValidationError: 校验失败时抛出
        """
        try:
            return model_class.model_validate(data)
        except ValidationError as e:
            raise HarnessValidationError(f"验证包校验失败：{e}")
    
    @staticmethod
    def validate_bundle(bundle_data: dict) -> ValidationBundle:
        """专用：验证 ValidationBundle"""
        return HarnessValidator.validate(ValidationBundle, bundle_data)
    
    @staticmethod
    def validate_evidence(evidence_data: dict) -> ReviewEvidence:
        """专用：验证 ReviewEvidence"""
        return HarnessValidator.validate(ReviewEvidence, evidence_data)


class HarnessValidationError(Exception):
    """Harness 校验失败异常"""
    pass
