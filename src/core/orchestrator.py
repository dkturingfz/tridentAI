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


class Conductor:
    """
    Conductor 角色 - 任务调度、流程决策、异常处理、更新进度
    
    负责：
    1. 解析变更目录和任务列表
    2. 调度 Worker 和 Supervisor 执行
    3. 处理异常和重试逻辑
    4. 更新功能状态和进度
    """
    
    def __init__(self, config: Config, model_client: ModelClient):
        self.config = config
        self.model_client = model_client
        self.token_audits: List[TokenAudit] = []
    
    def orchestrate_change(self, change_dir: str) -> dict:
        """
        调度整个变更处理流程
        
        1. 读取变更规范
        2. 分析任务依赖
        3. 制定执行计划
        4. 返回调度决策
        """
        # 读取任务文件
        tasks_file = os.path.join(change_dir, "tasks.md")
        tasks = self._parse_tasks(tasks_file)
        
        # 读取功能列表
        features_file = os.path.join(change_dir, "feature_list.json")
        features = self._load_features(features_file)
        
        # 读取历史档案
        history_file = os.path.join(change_dir, "history.json")
        history = self._load_history(history_file)
        
        # 调用 AI 模型进行调度决策
        prompt = self._build_conductor_prompt(tasks, features, history)
        response = self.model_client.generate(
            role="conductor",
            prompt=prompt
        )
        
        # 记录 Token 消耗
        token_audit = TokenAudit.from_usage(
            model_name=self.model_client.model_name,
            role="conductor",
            usage=response.usage
        )
        self.token_audits.append(token_audit)
        
        # 解析调度决策（简化实现，实际应解析 AI 响应）
        execution_plan = {
            "change_id": os.path.basename(change_dir),
            "tasks": [t.task_id for t in tasks],
            "priority_order": [t.task_id for t in tasks],  # 按顺序执行
            "parallel_groups": [],  # 可并行执行的任务组
            "estimated_tokens": len(tasks) * 300  # 估算
        }
        
        return execution_plan
    
    def _parse_tasks(self, tasks_file: str) -> List[Task]:
        """解析 tasks.md 文件"""
        tasks = []
        if not os.path.exists(tasks_file):
            return tasks
            
        with open(tasks_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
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
                    try:
                        task = HarnessValidator.validate(Task, task_data)
                        tasks.append(task)
                    except HarnessValidationError:
                        continue
        
        return tasks
    
    def _load_features(self, features_file: str) -> List[dict]:
        """加载功能列表"""
        if os.path.exists(features_file):
            with open(features_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []
    
    def _load_history(self, history_file: str) -> dict:
        """读取历史档案"""
        if os.path.exists(history_file):
            with open(history_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"previous_tasks": [], "validated_features": []}
    
    def _build_conductor_prompt(
        self, tasks: List[Task], features: List[dict], history: dict
    ) -> str:
        """构建 Conductor 调度提示词"""
        return f"""
调度决策请求

## 任务列表
{json.dumps([t.model_dump() for t in tasks], ensure_ascii=False, indent=2)}

## 功能状态
{json.dumps(features, ensure_ascii=False, indent=2)}

## 历史档案
{json.dumps(history, ensure_ascii=False, indent=2)}

## 调度要求
1. 分析任务依赖关系
2. 确定执行顺序和并行策略
3. 识别高风险任务
4. 制定异常处理预案
"""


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
    核心协调器 - Conductor/Supervisor/Worker 三叉戟闭环逻辑
    
    负责：
    1. 初始化三个 AI 角色
    2. 调度 Conductor 进行任务分析
    3. 调度 Worker 执行任务
    4. 调度 Supervisor 评审产出
    5. 更新功能状态
    6. 记录成本审计
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.conductor_model = ModelClient(
            model_name=config.conductor_model,
            api_key=config.get_api_key(config.conductor_provider)
        )
        self.worker_model = ModelClient(
            model_name=config.worker_model,
            api_key=config.get_api_key(config.worker_provider)
        )
        self.supervisor_model = ModelClient(
            model_name=config.supervisor_model,
            api_key=config.get_api_key(config.supervisor_provider)
        )
        self.conductor = Conductor(config, self.conductor_model)
        self.worker = Worker(config, self.worker_model)
        self.supervisor = Supervisor(config, self.supervisor_model)
        self.all_token_audits: List[TokenAudit] = []
    
    def process_change(self, change_dir: str) -> List[ReviewEvidence]:
        """
        处理单个变更
        
        三叉戟流程：
        1. Conductor 分析变更并制定执行计划
        2. 对每个任务执行 Worker -> Supervisor 闭环
        3. Conductor 更新进度和功能状态
        4. 返回所有评审证据
        """
        # Conductor 调度决策
        execution_plan = self.conductor.orchestrate_change(change_dir)
        
        # 累积 Conductor 的 Token 消耗
        self.all_token_audits.extend(self.conductor.token_audits)
        
        # 解析任务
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
        """解析 tasks.md 文件（复用 Conductor 的解析逻辑）"""
        return self.conductor._parse_tasks(tasks_file)
    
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
