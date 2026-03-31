"""
AI 互审系统 - 主入口

基于 Supervisor/Worker 模式的自动化代码评审系统
"""
import os
import sys
import json
import argparse
from datetime import datetime
from pathlib import Path

from src.core.config import Config
from src.core.orchestrator import Orchestrator
from src.harness.validator import HarnessValidator


def main():
    parser = argparse.ArgumentParser(
        description="AI 互审系统 - 自动化代码评审"
    )
    parser.add_argument(
        "--change-dir",
        type=str,
        default="openspec/changes/change-001",
        help="变更目录路径"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=".env",
        help="配置文件路径"
    )
    parser.add_argument(
        "--output",
        type=str,
        default="output",
        help="输出目录"
    )
    
    args = parser.parse_args()
    
    # 加载配置
    config = Config(env_file=args.config)
    
    # 初始化协调器
    orchestrator = Orchestrator(config)
    
    # 处理变更
    print(f"开始处理变更：{args.change_dir}")
    evidences = orchestrator.process_change(args.change_dir)
    
    # 保存评审证据
    output_dir = os.path.join(args.output, datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(output_dir, exist_ok=True)
    
    for evidence in evidences:
        evidence_file = os.path.join(
            output_dir, 
            f"evidence-{evidence.run_id}.json"
        )
        with open(evidence_file, 'w', encoding='utf-8') as f:
            json.dump(evidence.model_dump(), f, ensure_ascii=False, indent=2)
        print(f"证据已保存：{evidence_file}")
    
    # 生成成本报告
    cost_report = orchestrator.get_cost_report()
    cost_file = os.path.join(output_dir, "cost_report.json")
    with open(cost_file, 'w', encoding='utf-8') as f:
        json.dump(cost_report, f, ensure_ascii=False, indent=2)
    print(f"成本报告已保存：{cost_file}")
    
    # 输出摘要
    print("\n=== 评审摘要 ===")
    passed = sum(1 for e in evidences if e.result == "PASS")
    failed = sum(1 for e in evidences if e.result == "FAIL")
    print(f"总任务数：{len(evidences)}")
    print(f"通过：{passed}")
    print(f"失败：{failed}")
    print(f"总 Token 消耗：{cost_report['total_tokens']}")
    
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
