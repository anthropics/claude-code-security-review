# Claude Code 安全审查器 (Claude Code Security Reviewer)

[ [English](README.md) | **中文** ]

一款由 AI 驱动的安全审查 GitHub Action，利用 Claude 对代码变更进行安全漏洞分析。该 Action 依托 Anthropic 的 Claude Code 工具，为 Pull Request 提供具备深度语义理解的智能、上下文感知安全分析。更多详情请参阅[官方博客文章](https://www.anthropic.com/news/automate-security-reviews-with-claude-code)。

## 核心特性 (Features)

- **AI 驱动分析**：借助 Claude 的高阶推理能力与深度语义理解精准检测安全漏洞
- **Diff 感知扫描**：针对 PR，仅分析发生变更的文件，提升审查效率
- **PR 自动评论**：自动在存在安全隐患的 PR 代码行上发表审查评论
- **上下文语境理解**：超越传统模式匹配，深入理解代码语义与业务意图
- **语言无关**：全面支持各类主流编程语言
- **误报智能过滤**：内置高级过滤机制，有效降低告警噪音并聚焦真实高危漏洞

## 快速开始 (Quick Start)

将以下工作流配置添加至代码仓库的 `.github/workflows/security.yml` 文件中：

```yaml
name: Security Review

permissions:
  pull-requests: write  # 发表 PR 评论所需权限
  contents: read

on:
  pull_request:

jobs:
  security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha || github.sha }}
          fetch-depth: 2

      - uses: anthropics/claude-code-security-review@main
        with:
          comment-pr: true
          claude-api-key: ${{ secrets.CLAUDE_API_KEY }}
```

## 安全注意事项 (Security Considerations)

本 Action 尚未针对提示词注入（Prompt Injection）攻击进行专门加固，因此仅应用于审查受信任的 Pull Request。建议按照 [GitHub 仓库安全配置文档](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository#controlling-changes-from-forks-to-workflows-in-public-repositories) 启用“Require approval for all external contributors（所有外部贡献者均需审批）”选项，确保工作流仅在维护者审核通过后触发运行。

## 配置选项 (Configuration Options)

### Action 输入参数 (Action Inputs)

| 参数 (Input) | 描述 (Description) | 默认值 (Default) | 必填 (Required) |
|-------|-------------|---------|----------|
| `claude-api-key` | 用于安全分析的 Anthropic Claude API 密钥。<br>*注意*：该 API 密钥需同时启用 Claude API 与 Claude Code 使用权限。 | None | Yes |
| `comment-pr` | 是否在 PR 中发表漏洞发现评论 | `true` | No |
| `upload-results` | 是否将扫描结果作为构建产物（Artifacts）上传 | `true` | No |
| `exclude-directories` | 以逗号分隔的排除扫描目录列表 | None | No |
| `claude-model` | 指定使用的 Claude [模型名称](https://docs.anthropic.com/en/docs/about-claude/models/overview#model-names)。默认使用 Opus 4.1。 | `claude-opus-4-1-20250805` | No |
| `claudecode-timeout` | ClaudeCode 分析的超时时间（单位：分钟） | `20` | No |
| `run-every-commit` | 对每次提交均运行 ClaudeCode（跳过缓存检查）。警告：在包含大量提交的 PR 上可能会增加误报率。 | `false` | No |
| `false-positive-filtering-instructions` | 自定义误报过滤指令文本文件的路径 | None | No |
| `custom-security-scan-instructions` | 追加到审计提示词中的自定义安全扫描指令文本文件的路径 | None | No |

### Action 输出参数 (Action Outputs)

| 输出 (Output) | 描述 (Description) |
|--------|-------------|
| `findings-count` | 发现的安全问题总数 |
| `results-file` | 结果 JSON 文件的存储路径 |

## 工作原理 (How It Works)

### 系统架构 (Architecture)

```
claudecode/
├── github_action_audit.py  # GitHub Actions 主审计脚本
├── prompts.py              # 安全审计提示词模板
├── findings_filter.py      # 误报过滤核心逻辑
├── claude_api_client.py    # 用于误报过滤的 Claude API 客户端
├── json_parser.py          # 高鲁棒性 JSON 解析工具
├── requirements.txt        # Python 依赖清单
├── test_*.py               # 单元测试套件
└── evals/                  # 用于在任意 PR 上测试 CC 的评估工具链
```

### 工作流 (Workflow)

1. **PR 变更分析**：当 Pull Request 开启时，Claude 分析代码差异（Diff）以理解具体变更内容
2. **上下文审查**：Claude 结合完整上下文审视代码修改，把握代码意图及潜在安全影响
3. **漏洞生成**：识别安全问题并输出详尽成因解释、严重程度评级及修复建议
4. **误报过滤**：通过高级过滤层剔除低影响或易误报项，显著降低噪音
5. **PR 行级评论**：将最终确认的漏洞发现作为审查评论精准发布到对应代码行

## 安全分析能力 (Security Analysis Capabilities)

### 支持检测的漏洞类型 (Types of Vulnerabilities Detected)

- **注入攻击**：SQL 注入、命令注入、LDAP 注入、XPath 注入、NoSQL 注入、XXE
- **身份认证与授权**：认证失效、权限提升、不安全的直接对象引用（IDOR）、逻辑绕过、会话管理缺陷
- **敏感数据泄露**：硬编码密钥、敏感数据日志打印、信息泄露、违反个人身份信息（PII）处理规范
- **密码学问题**：弱加密算法、密钥管理不当、不安全的随机数生成
- **输入校验缺陷**：缺失校验、不当净化处理、缓冲区溢出
- **业务逻辑漏洞**：竞态条件（Race Conditions）、检查时与使用时（TOCTOU）时间差漏洞
- **配置安全问题**：不安全的默认配置、缺失安全响应头、过于宽松的 CORS 策略
- **供应链风险**：存在已知漏洞的依赖包、域名/包名抢注（Typosquatting）风险
- **代码执行漏洞**：反序列化导致的远程代码执行（RCE）、Pickle 注入、Eval 注入
- **跨站脚本攻击（XSS）**：反射型、存储型与 DOM 型 XSS

### 误报过滤机制 (False Positive Filtering)

工具会自动排除一系列低影响及易产生误报的问题类型，集中精力挖掘高危核心漏洞：
- 拒绝服务（DoS）类漏洞
- 速率限制（Rate Limiting）相关问题
- 内存/CPU 资源耗尽问题
- 缺乏明确危害证明的通用输入校验提示
- 开放重定向（Open Redirect）漏洞

误报过滤规则亦可根据具体项目的安全目标进行灵活微调。

### 相比传统 SAST 工具的优势 (Benefits Over Traditional SAST)

- **上下文语义理解**：真正理解代码语义与编写意图，而非机械匹配特征模式
- **极低误报率**：AI 驱动推理可精准研判代码是否真正存在可利用漏洞，大幅消除噪音
- **详尽的成因解释**：清晰阐明漏洞触发原理以及具体的修复改造方案
- **自适应学习**：支持注入组织级专属安全规范要求进行深度定制

## 安装与配置 (Installation & Setup)

### GitHub Actions

遵循上方的“快速开始”指引配置工作流即可，Action 会自动处理所有运行依赖。

### 本地开发与运行 (Local Development)

如需在本地针对特定 Pull Request 运行安全扫描器，请参阅[评估框架文档](claudecode/evals/README.md)。

<a id="security-review-slash-command"></a>

## Claude Code 集成：`/security-review` 命令 (Claude Code Integration)

Claude Code 默认内置了一个 `/security-review` [斜杠命令（Slash Command）](https://docs.anthropic.com/en/docs/claude-code/slash-commands)，将与 GitHub Action 完全一致的安全分析能力直接集成至本地 Claude Code 开发环境中。只需运行 `/security-review`，即可对所有待提交的代码变更执行全面安全审查。

### 自定义命令 (Customizing the Command)

默认的 `/security-review` 命令已能很好地满足绝大多数场景需求，同时也支持基于团队特定安全规范进行定制：

1. 将本仓库中的 [`security-review.md`](https://github.com/anthropics/claude-code-security-review/blob/main/.claude/commands/security-review.md?plain=1) 文件复制到您项目的 `.claude/commands/` 目录下。
2. 编辑 `security-review.md` 以调整安全分析行为。例如，可以在误报过滤指令中补充组织内部专属的安全审计规则。

## 自定义扫描配置 (Custom Scanning Configuration)

项目同样支持配置自定义扫描策略与误报过滤指令，更多细节请参阅 [`docs/`](docs/) 目录。

## 单元测试 (Testing)

运行完整测试套件以验证各项功能：

```bash
cd claude-code-security-review
# 运行全部测试
pytest claudecode -v
```

## 技术支持 (Support)

如遇问题或有任何疑问：
- 在本仓库中提交 Issue
- 查阅 [GitHub Actions 日志](https://docs.github.com/en/actions/monitoring-and-troubleshooting-workflows/viewing-workflow-run-history) 获取调试排查信息

## 许可证 (License)

MIT License - 详情请参阅 [LICENSE](LICENSE) 文件。

---

> **社区翻译免责声明**：本文档为开源社区提供的中文翻译版，仅供参考与学习交流。如翻译内容与英文原文存在出入，请以原版英文 [README.md](README.md) 为准。
