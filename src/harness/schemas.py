from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime, timezone
import uuid


class Task(BaseModel):
    """任务定义 - 对应 tasks.md 中的单行任务"""
    task_id: str = Field(..., description="任务 ID，如 1.1")
    summary: str = Field(..., description="任务摘要")
    ref_tag: str = Field(..., description="引用标签，如 #R1")
    status: Literal["pending", "in_progress", "done", "maxed"] = "pending"
    accept_criteria: str = Field(..., description="验收标准")
    test_scope: Literal["CLI", "GUI", "MIXED"] = Field(..., description="测试范围")
    
    @field_validator('ref_tag')
    @classmethod
    def validate_ref_tag(cls, v: str) -> str:
        if not v.startswith('#R') or not v[2:].isdigit():
            raise ValueError('ref_tag 必须符合 #R<n> 格式')
        return v


class Feature(BaseModel):
    """功能定义 - 对应 feature_list.json 中的条目"""
    ref: str = Field(..., description="引用 ID，如 R1")
    description: str
    passes: bool = False
    validated_at: Optional[datetime] = None
    evidence_path: Optional[str] = None


class TokenAudit(BaseModel):
    """成本审计 - 记录每个模型的 Token 消耗"""
    model_name: str
    role: Literal["supervisor", "worker", "conductor"]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    @classmethod
    def from_usage(cls, model_name: str, role: str, usage: dict) -> "TokenAudit":
        return cls(
            model_name=model_name,
            role=role,
            input_tokens=usage.get('prompt_tokens', 0),
            output_tokens=usage.get('completion_tokens', 0),
            total_tokens=usage.get('total_tokens', 0),
        )


class ValidationBundle(BaseModel):
    """验证包 - Worker 产出的可复现验证资源"""
    model_config = {"frozen": True}  # 验证包创建后不可变 (Pydantic v2)
    run_id: str = Field(default_factory=lambda: f"run-{uuid.uuid4().hex[:8]}")
    change_id: str
    task_id: str
    ref_tag: str
    scope: Literal["CLI", "GUI", "MIXED"]
    bundle_path: str = Field(..., description="验证包存储路径")
    run_script: str = Field(..., description="执行脚本名称，如 run.sh")
    startup_log_path: Optional[str] = None
    token_audits: List[TokenAudit] = Field(default_factory=list, frozen=False)
    
    def validate_bundle_exists(self) -> bool:
        """校验验证包目录及必需文件是否存在"""
        import os
        required_files = [
            os.path.join(self.bundle_path, self.run_script),
            os.path.join(self.bundle_path, "task.md"),
        ]
        if self.scope in ["GUI", "MIXED"]:
            required_files.append(os.path.join(self.bundle_path, "tests/"))
        return all(os.path.exists(f) for f in required_files)


class ReviewEvidence(BaseModel):
    """评审证据 - Supervisor 写入的最终结论"""
    run_id: str
    task_id: str
    ref_tag: str
    scope: Literal["CLI", "GUI", "MIXED"]
    validation_bundle: ValidationBundle
    validated_cli: Optional[str] = None
    validated_gui: Optional[str] = None
    exit_code: Optional[int] = None
    result: Literal["PASS", "FAIL"]
    git_commit: Optional[str] = None
    commit_msg: Optional[str] = None
    diffstat: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    token_audits: List[TokenAudit] = Field(default_factory=list)
    
    @field_validator('result')
    @classmethod
    def validate_pass_requires_commit(cls, v: str, info) -> str:
        if v == "PASS":
            # PASS 必须包含 git 提交信息
            values = info.data
            if not values.get('git_commit'):
                raise ValueError('PASS 结果必须包含 git_commit')
        return v
