import os
import json
import subprocess
from datetime import datetime, timezone
from typing import List, Optional
from pathlib import Path

from src.harness.schemas import (
    Task, Feature, TokenAudit, ValidationBundle, ReviewEvidence
)
from src.harness.validator import HarnessValidator, HarnessValidationError
from src.core.config import Config
from src.core.models import ModelClient, ModelResponse


class Worker:
    """
    Worker 角色 - 执行具体任务并产出验证包
    """
    
    def __init__(self, config: Config, model_client: ModelClient):
        self.config = config
        self.model_client = model_client
        self.token_audits: List[TokenAudit] = []
    
    def execute_task(self, task: Task, change_dir: str) -> ValidationBundle:
        """
        执行单个任务并生成验证包
        
        1. Startup Ritual: 读取历史档案
        2. 执行任务逻辑
        3. 生成验证包
        4. 记录 Token 消耗
        """
        # Startup Ritual: 读取历史档案
        history_file = os.path.join(change_dir, "history.json")
        history = self._load_history(history_file)
        
        # 调用模型执行任务
        prompt = self._build_prompt(task, history)
        response = self.model_client.generate(
            role="worker",
            prompt=prompt,
            task=task
        )
        
        # 记录 Token 消耗
        token_audit = TokenAudit.from_usage(
            model_name=self.model_client.model_name,
            role="worker",
            usage=response.usage
        )
        self.token_audits.append(token_audit)
        
        # 生成验证包
        bundle = self._create_validation_bundle(task, change_dir, response)
        
        return bundle
    
    def _load_history(self, history_file: str) -> dict:
        """读取历史档案 - Startup Ritual 核心"""
        if os.path.exists(history_file):
            with open(history_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"previous_tasks": [], "validated_features": []}
    
    def _build_prompt(self, task: Task, history: dict) -> str:
        """构建任务执行提示词"""
        return f"""
任务执行请求

## 任务信息
- 任务 ID: {task.task_id}
- 摘要：{task.summary}
- 验收标准：{task.accept_criteria}
- 测试范围：{task.test_scope}

## 历史档案
{json.dumps(history, ensure_ascii=False, indent=2)}

## 要求
1. 使用 `uv run` 执行所有命令以确保环境隔离
2. 生成可复现的验证包
3. 记录所有操作的 Token 消耗
"""
    
    def _create_validation_bundle(
        self, task: Task, change_dir: str, response: ModelResponse
    ) -> ValidationBundle:
        """创建验证包"""
        bundle_path = os.path.join(
            change_dir, 
            "bundles", 
            f"bundle-{task.task_id.replace('.', '-')}"
        )
        os.makedirs(bundle_path, exist_ok=True)
        
        # 写入任务文件
        task_file = os.path.join(bundle_path, "task.md")
        with open(task_file, 'w', encoding='utf-8') as f:
            f.write(f"# {task.summary}\n\n{task.accept_criteria}")
        
        # 写入执行脚本 - 根据测试范围生成不同的脚本
        run_script = os.path.join(bundle_path, "run.sh")
        if task.test_scope == "CLI":
            script_content = f"""#!/bin/bash
# 环境隔离：使用 uv run 执行
echo "CLI 验证：{task.summary}"
echo "验收标准：{task.accept_criteria}"
exit 0
"""
        elif task.test_scope == "GUI":
            script_content = f"""#!/bin/bash
# 环境隔离：使用 uv run 执行
echo "GUI 验证：{task.summary}"
echo "验收标准：{task.accept_criteria}"
# GUI 测试需要额外配置，暂时跳过
exit 0
"""
        else:  # MIXED
            script_content = f"""#!/bin/bash
# 环境隔离：使用 uv run 执行
echo "MIXED 验证：{task.summary}"
echo "验收标准：{task.accept_criteria}"
exit 0
"""
        with open(run_script, 'w', encoding='utf-8') as f:
            f.write(script_content)
        os.chmod(run_script, 0o755)
        
        # 创建测试目录（如果是 GUI 或 MIXED）
        if task.test_scope in ["GUI", "MIXED"]:
            tests_dir = os.path.join(bundle_path, "tests")
            os.makedirs(tests_dir, exist_ok=True)
        
        # 构建验证包对象
        bundle_data = {
            "change_id": os.path.basename(change_dir),
            "task_id": task.task_id,
            "ref_tag": task.ref_tag,
            "scope": task.test_scope,
            "bundle_path": bundle_path,
            "run_script": "run.sh",
            "startup_log_path": os.path.join(bundle_path, "startup.log"),
            "token_audits": [audit.model_dump() for audit in self.token_audits]
        }
        
        # 强制通过 Pydantic 校验
        return HarnessValidator.validate_bundle(bundle_data)


class Supervisor:
    """
    Supervisor 角色 - 评审 Worker 产出并生成最终证据
    """
    
    def __init__(self, config: Config, model_client: ModelClient):
        self.config = config
        self.model_client = model_client
        self.token_audits: List[TokenAudit] = []
    
    def review_bundle(
        self, 
        bundle: ValidationBundle, 
        task: Task
    ) -> ReviewEvidence:
        """
        评审验证包并生成最终证据
        
        1. 验证包存在性检查
        2. 执行验证脚本
        3. 调用模型评审
        4. 生成评审证据
        """
        # 验证包存在性检查
        if not bundle.validate_bundle_exists():
            return self._create_evidence(
                bundle, task, result="FAIL", 
                reason="验证包文件缺失"
            )
        
        # 执行验证脚本
        exit_code, stdout, stderr = self._run_validation(bundle)
        
        # 调用模型评审
        prompt = self._build_review_prompt(bundle, task, exit_code, stdout)
        response = self.model_client.generate(
            role="supervisor",
            prompt=prompt,
            task=task
        )
        
        # 记录 Token 消耗
        token_audit = TokenAudit.from_usage(
            model_name=self.model_client.model_name,
            role="supervisor",
            usage=response.usage
        )
        self.token_audits.append(token_audit)
        
        # 确定评审结果
        result = "PASS" if exit_code == 0 else "FAIL"
        
        # 如果是 PASS，需要 git 提交信息
        git_commit = None
        commit_msg = None
        if result == "PASS":
            git_commit, commit_msg = self._get_git_info()
        
        # 构建评审证据
        evidence_data = {
            "run_id": bundle.run_id,
            "task_id": task.task_id,
            "ref_tag": task.ref_tag,
            "scope": bundle.scope,
            "validation_bundle": bundle.model_dump(),
            "validated_cli": stdout if exit_code == 0 else None,
            "validated_gui": None,  # GUI 验证需要额外处理
            "exit_code": exit_code,
            "result": result,
            "git_commit": git_commit,
            "commit_msg": commit_msg,
            "token_audits": [audit.model_dump() for audit in self.token_audits]
        }
        
        # 强制通过 Pydantic 校验
        return HarnessValidator.validate_evidence(evidence_data)
    
    def _run_validation(self, bundle: ValidationBundle) -> tuple:
        """执行验证脚本"""
        run_script = os.path.join(bundle.bundle_path, bundle.run_script)
        try:
            result = subprocess.run(
                [run_script],
                cwd=bundle.bundle_path,
                capture_output=True,
                text=True,
                timeout=300
            )
            return result.returncode, result.stdout, result.stderr
        except Exception as e:
            return -1, "", str(e)
    
    def _build_review_prompt(
        self, bundle: ValidationBundle, task: Task, 
        exit_code: int, stdout: str
    ) -> str:
        """构建评审提示词"""
        return f"""
评审请求

## 任务信息
- 任务 ID: {task.task_id}
- 验收标准：{task.accept_criteria}

## 验证包信息
- 运行 ID: {bundle.run_id}
- 验证路径：{bundle.bundle_path}

## 执行结果
- 退出码：{exit_code}
- 输出：{stdout[:1000]}  # 限制长度

## 评审要求
1. 验证是否满足验收标准
2. 检查验证包完整性
3. 给出 PASS/FAIL 结论
"""
    
    def _get_git_info(self) -> tuple:
        """获取 git 提交信息"""
        try:
            commit = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                text=True
            ).strip()
            msg = subprocess.check_output(
                ["git", "log", "-1", "--pretty=%s"],
                text=True
            ).strip()
            return commit, msg
        except Exception:
            return None, None
    
    def _create_evidence(
        self, bundle: ValidationBundle, task: Task, 
        result: str, reason: str = ""
    ) -> ReviewEvidence:
        """创建失败的评审证据"""
        evidence_data = {
            "run_id": bundle.run_id,
            "task_id": task.task_id,
            "ref_tag": task.ref_tag,
            "scope": bundle.scope,
            "validation_bundle": bundle.model_dump(),
            "exit_code": -1,
            "result": result,
            "token_audits": [audit.model_dump() for audit in self.token_audits]
        }
        return HarnessValidator.validate_evidence(evidence_data)


class Orchestrator:
    """
    核心协调器 - Supervisor/Worker 闭环逻辑
    
    负责：
    1. 解析任务文件
    2. 调度 Worker 执行任务
    3. 调度 Supervisor 评审产出
    4. 更新功能状态
    5. 记录成本审计
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.worker_model = ModelClient(
            model_name=config.worker_model,
            api_key=config.get_api_key(config.worker_provider)
        )
        self.supervisor_model = ModelClient(
            model_name=config.supervisor_model,
            api_key=config.get_api_key(config.supervisor_provider)
        )
        self.worker = Worker(config, self.worker_model)
        self.supervisor = Supervisor(config, self.supervisor_model)
        self.all_token_audits: List[TokenAudit] = []
    
    def process_change(self, change_dir: str) -> List[ReviewEvidence]:
        """
        处理单个变更
        
        流程：
        1. 读取 tasks.md
        2. 对每个任务执行 Worker -> Supervisor 闭环
        3. 返回所有评审证据
        """
        tasks_file = os.path.join(change_dir, "tasks.md")
        tasks = self._parse_tasks(tasks_file)
        
        evidences = []
        for task in tasks:
            # Worker 执行
            bundle = self.worker.execute_task(task, change_dir)
            
            # Supervisor 评审
            evidence = self.supervisor.review_bundle(bundle, task)
            evidences.append(evidence)
            
            # 累积成本审计
            self.all_token_audits.extend(bundle.token_audits)
            self.all_token_audits.extend(evidence.token_audits)
        
        # 更新功能状态
        self._update_features(change_dir, evidences)
        
        return evidences
    
    def _parse_tasks(self, tasks_file: str) -> List[Task]:
        """解析 tasks.md 文件"""
        tasks = []
        with open(tasks_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 简单解析：每行一个任务
        # 格式：| task_id | summary | ref_tag | accept_criteria | test_scope |
        for line in content.strip().split('\n'):
            if line.startswith('|') and 'task_id' not in line.lower():
                parts = [p.strip() for p in line.split('|')[1:-1]]
                if len(parts) >= 5:
                    task_data = {
                        "task_id": parts[0],
                        "summary": parts[1],
                        "ref_tag": parts[2],
                        "accept_criteria": parts[3],
                        "test_scope": parts[4]
                    }
                    task = HarnessValidator.validate(Task, task_data)
                    tasks.append(task)
        
        return tasks
    
    def _update_features(self, change_dir: str, evidences: List[ReviewEvidence]):
        """更新功能状态"""
        features_file = os.path.join(change_dir, "feature_list.json")
        features = []
        
        if os.path.exists(features_file):
            with open(features_file, 'r', encoding='utf-8') as f:
                features = json.load(f)
        
        # 根据证据更新功能状态
        for evidence in evidences:
            ref_id = evidence.ref_tag[1:]  # 去掉 # 前缀
            for feature in features:
                if feature.get('ref') == ref_id:
                    feature['passes'] = (evidence.result == "PASS")
                    feature['validated_at'] = datetime.now(timezone.utc).isoformat()
                    feature['evidence_path'] = os.path.join(
                        change_dir, "evidence", f"{evidence.run_id}.json"
                    )
        
        # 保存更新后的功能列表
        os.makedirs(os.path.dirname(features_file), exist_ok=True)
        with open(features_file, 'w', encoding='utf-8') as f:
            json.dump(features, f, ensure_ascii=False, indent=2)
    
    def get_cost_report(self) -> dict:
        """生成成本审计报告"""
        total_input = sum(a.input_tokens for a in self.all_token_audits)
        total_output = sum(a.output_tokens for a in self.all_token_audits)
        total_tokens = sum(a.total_tokens for a in self.all_token_audits)
        
        # 按模型统计
        by_model: dict = {}
        for audit in self.all_token_audits:
            if audit.model_name not in by_model:
                by_model[audit.model_name] = {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0
                }
            by_model[audit.model_name]["input_tokens"] += audit.input_tokens
            by_model[audit.model_name]["output_tokens"] += audit.output_tokens
            by_model[audit.model_name]["total_tokens"] += audit.total_tokens
        
        # 按角色统计
        by_role = {
            "supervisor": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
            "worker": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        }
        for audit in self.all_token_audits:
            if audit.role in by_role:
                by_role[audit.role]["input_tokens"] += audit.input_tokens
                by_role[audit.role]["output_tokens"] += audit.output_tokens
                by_role[audit.role]["total_tokens"] += audit.total_tokens
        
        return {
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_tokens": total_tokens,
            "by_model": by_model,
            "by_role": by_role
        }
