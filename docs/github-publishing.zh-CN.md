# 发布 SkillDrift 到 GitHub

## 创建仓库

1. 打开 [GitHub 新建仓库](https://github.com/new)，仓库名填 `SkillDrift`。按你的发布意图选择可见性。
2. 粘贴下面的 Description。首次推送使用本地 README，因此新建仓库时跳过 README、.gitignore 和许可证的自动初始化。需要开源许可时，选定条款后再把许可证文件加入项目。
3. 创建后复制 GitHub 提供的 HTTPS 仓库地址。

**Description**

> Git-aware drift detection for agent skills. Validate repository references, scripts, and dependencies, and surface actionable findings in pull requests.

**Topics**

`agent-skills` · `ai-agents` · `static-analysis` · `developer-tools` · `github-actions` · `continuous-integration` · `python`

## 从 PowerShell 推送

在 `YOUR_HANDLE` 处填写 GitHub 用户名。如果使用组织仓库，就填写组织名。

```powershell
Set-Location -LiteralPath 'D:\GitHub\SkillDrift'
py -3.12 -m unittest discover -s tests -v
py -3.12 -m skilldrift
git init -b main
git add -- .gitignore .github README.md action.yml docs examples pyproject.toml skilldrift skills tests
git diff --cached --check
git diff --cached --stat
git status --short
```

确认暂存清单只包含准备发布的文件后，创建提交并推送。

```powershell
git commit -m "Release SkillDrift 0.1.0"
git remote add origin https://github.com/YOUR_HANDLE/SkillDrift.git
git push -u origin main
```

如果 `git remote -v` 已显示一个 `origin`，先核对它指向的仓库，然后跳过 `git remote add origin`。首次使用 HTTPS 推送时，按 Git 的登录提示完成身份验证。

刷新仓库首页，在 **About** 右侧点齿轮，分别填入 Description 和 Topics。打开 **Actions**，确认 `SkillDrift CI` 的测试和漂移检查通过，再核对 README 中的架构图和终端图。
