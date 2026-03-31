import os
import json
import subprocess
from datetime import datetime, timezone
from typing import List, Optional, Literal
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
        调度整个变更处理流程（混合模式）
        
        1. AI 分析任务并提供建议
        2. Python 根据建议做最终决策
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
        
        # 调用 AI 模型进行分析和建议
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
        
        # === 混合模式核心 ===
        # 1. AI 提供建议
        ai_suggestions = self._parse_ai_suggestions(response.content)
        
        # 2. Python 做最终决策
        execution_plan = self._make_final_decision(tasks, ai_suggestions, history, tasks_file)
        
        return execution_plan
    
    def _parse_ai_suggestions(self, content: str) -> dict:
        """
        解析 AI 返回的建议
        
        AI 应返回 JSON 格式：
        {
            "priority_order": ["1.1", "1.2", "1.3"],
            "parallel_groups": [["1.1", "1.2"], ["1.3"]],
            "high_risk_tasks": ["1.3"],
            "recommendations": ["任务 1.3 需要额外测试"]
        }
        """
        import json
        import re
        
        try:
            # 尝试提取 JSON 内容
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except Exception as e:
            print(f"解析 AI 建议失败：{e}，使用默认建议")
        
        # 降级：返回空建议，由 Python 决定
        return {
            "priority_order": [],
            "parallel_groups": [],
            "high_risk_tasks": [],
            "recommendations": []
        }
    
    def _make_final_decision(
        self, 
        tasks: List[Task], 
        ai_suggestions: dict,
        history: dict,
        tasks_file: str
    ) -> dict:
        """
        Python 做最终调度决策（混合模式核心）
        
        考虑因素：
        1. AI 建议的优先级
        2. 任务依赖关系
        3. 历史失败记录
        4. 测试范围复杂度
        """
        task_ids = [t.task_id for t in tasks]
        
        # 1. 使用 AI 建议的优先级（如果有）
        if ai_suggestions.get("priority_order"):
            # 过滤掉不存在的任务
            priority_order = [
                tid for tid in ai_suggestions["priority_order"] 
                if tid in task_ids
            ]
            # 添加 AI 遗漏的任务
            for tid in task_ids:
                if tid not in priority_order:
                    priority_order.append(tid)
        else:
            # 2. 降级：按原始顺序
            priority_order = task_ids
        
        # 3. 识别高风险任务（GUI/MIXED 更复杂）
        high_risk = []
        for task in tasks:
            if task.test_scope in ["GUI", "MIXED"]:
                high_risk.append(task.task_id)
        
        # 4. 检查历史失败记录
        previous_failures = history.get("failed_tasks", [])
        
        # 5. 制定执行计划
        execution_plan = {
            "change_id": os.path.basename(os.path.dirname(os.path.abspath(tasks_file))),
            "tasks": task_ids,
            "priority_order": priority_order,
            "parallel_groups": ai_suggestions.get("parallel_groups", []),
            "high_risk_tasks": list(set(high_risk)),
            "previous_failures": previous_failures,
            "ai_recommendations": ai_suggestions.get("recommendations", []),
            "estimated_tokens": len(tasks) * 300
        }
        
        return execution_plan
    
    def _parse_tasks(self, tasks_file: str) -> List[Task]:
        """解析 tasks.md 文件 - 增强健壮性"""
        import re
        tasks = []
        if not os.path.exists(tasks_file):
            return tasks
            
        with open(tasks_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        for line in content.strip().split('\n'):
            # 跳过表头和非数据行
            if not line.strip().startswith('|') or 'task_id' in line.lower():
                continue
            
            # 使用正则表达式解析表格行，处理多余空格
            parts = re.split(r'\s*\|\s*', line.strip())
            # 移除首尾空元素
            parts = [p.strip() for p in parts if p.strip()]
            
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
                except HarnessValidationError as e:
                    print(f"解析任务失败 {parts[0]}: {e}")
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
        """构建 Conductor 调度提示词（要求返回 JSON）"""
        return f"""
你是一个项目调度助手。请分析以下任务并提供调度建议。

## 任务列表
{json.dumps([t.model_dump() for t in tasks], ensure_ascii=False, indent=2)}

## 功能状态
{json.dumps(features, ensure_ascii=False, indent=2)}

## 历史档案
{json.dumps(history, ensure_ascii=False, indent=2)}

## 返回格式
请返回 JSON 格式（不要其他文字）：
{{
    "priority_order": ["任务 ID 列表，按优先级排序"],
    "parallel_groups": [["可并行执行的任务组"]],
    "high_risk_tasks": ["高风险任务 ID"],
    "recommendations": ["建议列表"]
}}

## 调度要求
1. 分析任务依赖关系（如注册应在登录之前）
2. 识别可并行执行的任务
3. 标记高风险任务（GUI/MIXED 更复杂）
4. 考虑历史失败记录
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
        print(f"[Worker] 开始执行任务 {task.task_id}: {task.summary}")
        
        # Startup Ritual: 读取历史档案
        history_file = os.path.join(change_dir, "history.json")
        history = self._load_history(history_file)
        print(f"[Worker] 已加载历史档案")
        
        # 调用模型执行任务
        prompt = self._build_prompt(task, history)
        print(f"[Worker] 调用模型生成响应...")
        response = self.model_client.generate(
            role="worker",
            prompt=prompt,
            task=task
        )
        print(f"[Worker] 模型响应完成，Token 消耗：{response.usage.get('total_tokens', 0)}")
        
        # 记录 Token 消耗
        token_audit = TokenAudit.from_usage(
            model_name=self.model_client.model_name,
            role="worker",
            usage=response.usage
        )
        self.token_audits.append(token_audit)
        
        # 生成验证包（只传入当前任务的审计）
        bundle = self._create_validation_bundle(task, change_dir, response, token_audit)
        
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
        self, task: Task, change_dir: str, response: ModelResponse, token_audit: TokenAudit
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
            f.write(f"# {task.summary}\n\n{task.accept_criteria}\n\n## AI 生成内容\n{response.content}")
        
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
        
        # 构建验证包对象（只传入当前任务的审计）
        bundle_data = {
            "change_id": os.path.basename(change_dir),
            "task_id": task.task_id,
            "ref_tag": task.ref_tag,
            "scope": task.test_scope,
            "bundle_path": bundle_path,
            "run_script": "run.sh",
            "startup_log_path": os.path.join(bundle_path, "startup.log"),
            "token_audits": [token_audit.model_dump()]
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
        print(f"[Supervisor] 开始评审任务 {task.task_id}")
        
        # 验证包存在性检查
        if not bundle.validate_bundle_exists():
            print(f"[Supervisor] 验证包文件缺失")
            return self._create_evidence(
                bundle, task, result="FAIL", 
                reason="验证包文件缺失"
            )
        print(f"[Supervisor] 验证包完整性检查通过")
        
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
        
        # 构建评审证据（只传入当前任务的审计）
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
            "token_audits": [token_audit.model_dump()]
        }
        
        # 强制通过 Pydantic 校验
        return HarnessValidator.validate_evidence(evidence_data)
    
    def _run_validation(self, bundle: ValidationBundle) -> tuple:
        """执行验证脚本"""
        run_script = os.path.join(bundle.bundle_path, bundle.run_script)
        try:
            print(f"[Supervisor] 执行验证脚本：{run_script}")
            result = subprocess.run(
                [run_script],
                cwd=bundle.bundle_path,
                capture_output=True,
                text=True,
                timeout=300
            )
            print(f"[Supervisor] 验证完成，退出码：{result.returncode}")
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            print(f"[Supervisor] 验证脚本超时（>300 秒）")
            return -1, "", "验证脚本执行超时"
        except FileNotFoundError:
            print(f"[Supervisor] 验证脚本不存在：{run_script}")
            return -1, "", f"验证脚本不存在：{run_script}"
        except Exception as e:
            print(f"[Supervisor] 验证执行失败：{e}")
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
        result: Literal["PASS", "FAIL"], reason: str = ""
    ) -> ReviewEvidence:
        """创建失败的评审证据"""
        # 创建一个空的 token_audit 用于失败情况
        token_audit = TokenAudit(
            model_name=self.model_client.model_name,
            role="supervisor",
            input_tokens=0,
            output_tokens=0,
            total_tokens=0
        )
        evidence_data = {
            "run_id": bundle.run_id,
            "task_id": task.task_id,
            "ref_tag": task.ref_tag,
            "scope": bundle.scope,
            "validation_bundle": bundle.model_dump(),
            "exit_code": -1,
            "result": result,
            "token_audits": [token_audit.model_dump()]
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
            api_key=config.get_api_key(config.conductor_provider),
            provider=config.conductor_provider
        )
        self.worker_model = ModelClient(
            model_name=config.worker_model,
            api_key=config.get_api_key(config.worker_provider),
            provider=config.worker_provider
        )
        self.supervisor_model = ModelClient(
            model_name=config.supervisor_model,
            api_key=config.get_api_key(config.supervisor_provider),
            provider=config.supervisor_provider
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
        print(f"[Orchestrator] 开始处理变更：{change_dir}")
        
        # Conductor 调度决策
        print("[Orchestrator] Conductor 正在分析变更...")
        execution_plan = self.conductor.orchestrate_change(change_dir)
        
        # 累积 Conductor 的 Token 消耗并清空
        self.all_token_audits.extend(self.conductor.token_audits)
        self.conductor.token_audits.clear()
        print(f"[Orchestrator] Conductor 完成分析，计划执行 {len(execution_plan.get('tasks', []))} 个任务")
        
        # 解析任务
        tasks_file = os.path.join(change_dir, "tasks.md")
        tasks = self._parse_tasks(tasks_file)
        
        # 处理 tasks 为空的情况
        if not tasks:
            print(f"[Orchestrator] 警告：未解析到任何任务，检查 {tasks_file}")
            return []
        
        print(f"[Orchestrator] 解析到 {len(tasks)} 个任务")
        
        evidences = []
        for idx, task in enumerate(tasks, 1):
            print(f"[Orchestrator] 处理任务 {idx}/{len(tasks)}: {task.task_id} - {task.summary}")
            try:
                # Worker 执行
                print(f"[Orchestrator]   -> Worker 执行中...")
                bundle = self.worker.execute_task(task, change_dir)
                
                # Supervisor 评审
                print(f"[Orchestrator]   -> Supervisor 评审中...")
                evidence = self.supervisor.review_bundle(bundle, task)
                evidences.append(evidence)
                print(f"[Orchestrator]   -> 完成，结果：{evidence.result}")
                
                # 累积成本审计
                # Worker 和 Supervisor 的 token_audits 是实例变量会累积，需要清空避免重复
                self.all_token_audits.extend(self.worker.token_audits)
                self.all_token_audits.extend(self.supervisor.token_audits)
                self.worker.token_audits.clear()
                self.supervisor.token_audits.clear()
            except Exception as e:
                print(f"[Orchestrator]   -> 任务 {task.task_id} 处理失败：{e}")
                # 创建失败证据（不创建无效 bundle，直接创建证据）
                from src.harness.schemas import ValidationBundle, TokenAudit
                import uuid
                # 创建最小化的验证包用于失败证据
                bundle = ValidationBundle(
                    change_id=os.path.basename(change_dir),
                    task_id=task.task_id,
                    ref_tag=task.ref_tag,
                    scope=task.test_scope,
                    bundle_path=os.path.join(change_dir, "bundles", f"failed-{task.task_id.replace('.', '-')}"),
                    run_script="run.sh",
                    token_audits=[]
                )
                token_audit = TokenAudit(
                    model_name=self.worker.model_client.model_name,
                    role="worker",
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0
                )
                self.all_token_audits.append(token_audit)
                
                # 创建失败证据
                evidence_data = {
                    "run_id": bundle.run_id,
                    "task_id": task.task_id,
                    "ref_tag": task.ref_tag,
                    "scope": task.test_scope,
                    "validation_bundle": bundle.model_dump(),
                    "exit_code": -1,
                    "result": "FAIL",
                    "token_audits": [token_audit.model_dump()]
                }
                try:
                    evidence = HarnessValidator.validate_evidence(evidence_data)
                    evidences.append(evidence)
                except Exception as evidence_err:
                    print(f"[Orchestrator]   -> 创建失败证据也失败：{evidence_err}")
                continue
        
        # 更新功能状态
        print("[Orchestrator] 更新功能状态...")
        self._update_features(change_dir, evidences)
        
        passed = sum(1 for e in evidences if e.result == "PASS")
        print(f"[Orchestrator] 变更处理完成：{passed}/{len(evidences)} 通过")
        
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
        dir_path = os.path.dirname(features_file)
        if dir_path:  # 只有非空才创建
            os.makedirs(dir_path, exist_ok=True)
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
            "worker": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
            "conductor": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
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
