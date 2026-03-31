"""
Harness 单元测试 - 验证 Pydantic 模型校验
"""
import pytest
from datetime import datetime
from src.harness.schemas import (
    Task, Feature, TokenAudit, ValidationBundle, ReviewEvidence
)
from src.harness.validator import HarnessValidator, HarnessValidationError


class TestTask:
    """Task 模型测试"""
    
    def test_valid_task(self):
        """测试有效任务"""
        task = Task(
            task_id="1.1",
            summary="测试任务",
            ref_tag="#R1",
            accept_criteria="验收标准",
            test_scope="CLI"
        )
        assert task.task_id == "1.1"
        assert task.status == "pending"
    
    def test_invalid_ref_tag(self):
        """测试无效引用标签"""
        with pytest.raises(ValueError):
            Task(
                task_id="1.1",
                summary="测试任务",
                ref_tag="R1",  # 缺少 #
                accept_criteria="验收标准",
                test_scope="CLI"
            )
    
    def test_invalid_ref_tag_format(self):
        """测试无效引用标签格式"""
        with pytest.raises(ValueError):
            Task(
                task_id="1.1",
                summary="测试任务",
                ref_tag="#RA1",  # 包含字母
                accept_criteria="验收标准",
                test_scope="CLI"
            )


class TestTokenAudit:
    """TokenAudit 模型测试"""
    
    def test_from_usage_worker(self):
        """测试从使用量创建 - worker 角色"""
        usage = {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "total_tokens": 150
        }
        audit = TokenAudit.from_usage(
            model_name="gpt-4",
            role="worker",
            usage=usage
        )
        assert audit.input_tokens == 100
        assert audit.output_tokens == 50
        assert audit.total_tokens == 150
        assert audit.role == "worker"
        assert isinstance(audit.timestamp, datetime)
    
    def test_from_usage_conductor(self):
        """测试从使用量创建 - conductor 角色"""
        usage = {
            "prompt_tokens": 200,
            "completion_tokens": 100,
            "total_tokens": 300
        }
        audit = TokenAudit.from_usage(
            model_name="gpt-4o",
            role="conductor",
            usage=usage
        )
        assert audit.input_tokens == 200
        assert audit.output_tokens == 100
        assert audit.total_tokens == 300
        assert audit.role == "conductor"
    
    def test_from_usage_supervisor(self):
        """测试从使用量创建 - supervisor 角色"""
        usage = {
            "prompt_tokens": 150,
            "completion_tokens": 75,
            "total_tokens": 225
        }
        audit = TokenAudit.from_usage(
            model_name="gpt-4o",
            role="supervisor",
            usage=usage
        )
        assert audit.input_tokens == 150
        assert audit.output_tokens == 75
        assert audit.total_tokens == 225
        assert audit.role == "supervisor"


class TestValidationBundle:
    """ValidationBundle 模型测试"""
    
    def test_create_bundle(self):
        """测试创建验证包"""
        bundle = ValidationBundle(
            change_id="change-001",
            task_id="1.1",
            ref_tag="#R1",
            scope="CLI",
            bundle_path="/tmp/bundle",
            run_script="run.sh"
        )
        assert bundle.run_id.startswith("run-")
        assert bundle.scope == "CLI"


class TestReviewEvidence:
    """ReviewEvidence 模型测试"""
    
    def test_pass_requires_commit(self):
        """测试 PASS 结果必须包含 git_commit"""
        bundle = ValidationBundle(
            change_id="change-001",
            task_id="1.1",
            ref_tag="#R1",
            scope="CLI",
            bundle_path="/tmp/bundle",
            run_script="run.sh"
        )
        
        # PASS 但没有 git_commit 应该失败
        with pytest.raises(ValueError) as exc_info:
            ReviewEvidence(
                run_id="run-123",
                task_id="1.1",
                ref_tag="#R1",
                scope="CLI",
                validation_bundle=bundle,
                result="PASS"
                # 缺少 git_commit
            )
        assert "git_commit" in str(exc_info.value)
    
    def test_fail_without_commit(self):
        """测试 FAIL 结果不需要 git_commit"""
        bundle = ValidationBundle(
            change_id="change-001",
            task_id="1.1",
            ref_tag="#R1",
            scope="CLI",
            bundle_path="/tmp/bundle",
            run_script="run.sh"
        )
        
        evidence = ReviewEvidence(
            run_id="run-123",
            task_id="1.1",
            ref_tag="#R1",
            scope="CLI",
            validation_bundle=bundle,
            result="FAIL"
        )
        assert evidence.result == "FAIL"


class TestHarnessValidator:
    """HarnessValidator 测试"""
    
    def test_validate_success(self):
        """测试验证成功"""
        data = {
            "task_id": "1.1",
            "summary": "测试任务",
            "ref_tag": "#R1",
            "accept_criteria": "验收标准",
            "test_scope": "CLI"
        }
        task = HarnessValidator.validate(Task, data)
        assert task.task_id == "1.1"
    
    def test_validate_failure(self):
        """测试验证失败"""
        data = {
            "task_id": "1.1",
            "summary": "测试任务",
            "ref_tag": "INVALID",  # 无效格式
            "accept_criteria": "验收标准",
            "test_scope": "CLI"
        }
        with pytest.raises(HarnessValidationError):
            HarnessValidator.validate(Task, data)
    
    def test_validate_bundle(self):
        """测试验证包专用方法"""
        data = {
            "change_id": "change-001",
            "task_id": "1.1",
            "ref_tag": "#R1",
            "scope": "CLI",
            "bundle_path": "/tmp/bundle",
            "run_script": "run.sh"
        }
        bundle = HarnessValidator.validate_bundle(data)
        assert bundle.change_id == "change-001"
    
    def test_validate_evidence(self):
        """测试证据专用方法"""
        bundle = ValidationBundle(
            change_id="change-001",
            task_id="1.1",
            ref_tag="#R1",
            scope="CLI",
            bundle_path="/tmp/bundle",
            run_script="run.sh"
        )
        data = {
            "run_id": "run-123",
            "task_id": "1.1",
            "ref_tag": "#R1",
            "scope": "CLI",
            "validation_bundle": bundle.model_dump(),
            "result": "FAIL"
        }
        evidence = HarnessValidator.validate_evidence(data)
        assert evidence.result == "FAIL"
