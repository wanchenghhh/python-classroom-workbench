# Python课堂复习工作台

本机浏览器里的 Python 课堂资料与复习工作台。首页可以继续最近笔记、未完成的练习或今日复习。「课堂知识」提供课程目录、自动换行的代码与引用笔记。「我的笔记」支持独立笔记、标签和代码块。「练习」提供读输出、找错和短代码改写。「错题复习」保存历次作答、错因、到期日期和掌握验证。

## 在 Windows 上打开

1. 在文件资源管理器打开本产品文件夹，双击 `启动工作台.cmd`。
2. 等浏览器自动打开[学习首页](http://127.0.0.1:3000/)。点「课堂知识」，使用「导入课堂资料」从已配置目录读取文件。Python 原例按语法着色，长行自动换行，长课件可以点「展开代码」。
3. 已经打开工作台时，再次双击会直接打开现有首页。用完后回到首次启动的窗口按 Enter 停止服务。笔记与练习记录保存在产品的 `data/`。

如迁移到另一台电脑，在 PowerShell 打开本产品目录并依次安装依赖及构建。

```powershell
python -m venv backend/.venv
& ./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
& ./backend/.venv/Scripts/python.exe ./scripts/install_evaluator.py
Set-Location frontend
$env:NEXT_TELEMETRY_DISABLED = '1'
npm.cmd ci
npm.cmd run build
```

安装完成后，回到产品目录双击启动文件。将自己的课件放在产品的 `courses/`，或在本机 `backend/.env` 设置 `COURSE_ROOT` 指向现有课件目录。示例见 [配置模板](backend/.env.example)。DeepSeek Key 仅填在本机 `backend/.env` 的 `DEEPSEEK_API_KEY=` 后，保存后重新启动。模型月预算为 20 元。

## 如何验收

按[阶段 3-2 验收清单](docs/evidence/阶段3-2/照着做清单.md)核对双击启动、课堂原例、笔记、练习和错题复习。按 Tab 可以从导航前的「跳到主要内容」直接进入当前页面。导入提示中的「查看未能读取的文件」可以展开查看原因。

跟随 [阶段 2-3 验收操作清单](docs/evidence/阶段2-3/照着做清单.md)。阶段验证脚本在工具包根目录运行。

```bash
bash kit.sh 自检 Python课堂复习工作台
```

阶段 2-3 和 3-1 的真实验证使用 `scripts/review_test_server.py`。在产品 `data/` 下准备测试日历 UTF-8 文本，写一行 `YYYY-MM-DD`。将隔离库路径和日期文件分别传给 `--database` 和 `--clock-file`，为验证服务选独立的本机端口。阶段 3-1 的库名使用 `validation-stage3-1.sqlite3`，并将 `COURSE_ROOT` 指向合成课件目录。冒烟脚本使用相同的 `DB_PATH`、`--port`、`--clock-file` 和 `--stage 阶段3-1`。真实验证发送合成样例，日常工作台按本机日历安排到期复习。

复习规则、历史保留和数据恢复见 [阶段 2-3 技术开发文档](docs/阶段文档/阶段2-3技术开发文档.md)。

GitHub 仓库包含源码、启动脚本、阶段文档和合成样例截图。原始 PRD、课件、学习数据与原始验收日志保存在本机。
