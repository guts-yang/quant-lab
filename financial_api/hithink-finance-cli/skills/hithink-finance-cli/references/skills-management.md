# Skills 管理

全局 npm 安装的 postinstall 默认只将一个 `hithink-finance-cli` Skill 链接到用户的 `~/.agents/skills` 和 `~/.workbuddy/skills`。各 Agent 共用 CLI 用户数据目录中的一份内容，Windows 使用 junction，其他系统使用目录 symlink。

## 检查、绑定和更新

```bash
hithink-finance skills status --format json
hithink-finance skills sync --repair --format json
hithink-finance skills sync --agent claude-code --format json
hithink-finance skills sync --agent dsh --directory <absolute-path> --format json
```

- 显式目标追加到保存的绑定中，升级继续更新默认及已绑定目标，不检测和添加其他客户端。
- 先核对宿主实际的 Skills 发现目录；自定义位置通过一个具体目标与 `--directory` 的绝对路径保存。DSH 未覆盖时使用 `$DSH_HOME/skills`，缺省为 `~/.dsh/skills`。
- 安装前可设置 `HITHINK_FINANCE_SKILLS_AGENTS` 为逗号分隔的具体目标名称，追加所需绑定。`universal` 代表 `~/.agents/skills`。
- `status` 校验包内 manifest、共享内容和逐目标链接；`ready` 表示文件有效，客户端可能仍需刷新或新建会话。
- 目录冲突、链接权限或客户端发现异常会报告具体目标；确认目标目录后修复，不覆盖用户占用路径。

## 旧版迁移与移除

首次跨新版升级会清理可验证归属的旧 CLI Skills，切换到两个默认入口并提示重新绑定其他 Agent。用户修改过的副本和未知内容保留并报告冲突；修复后再次 `sync` 完成剩余迁移。迁移只执行一次，之后不会重置绑定。用户此前禁用的同步状态继续保留。

```bash
hithink-finance skills remove --agent workbuddy --format json
hithink-finance skills remove --format json
```

移除单一目标会保存排除状态，升级不恢复；显式绑定该目标可重新启用。移除全部会禁用自动安装，手动 `sync` 才重新启用。npm 使用 `--ignore-scripts` 时，安装后手动执行 `skills sync --repair`。卸载前使用 CLI `uninstall --yes` 或 `skills remove` 清理托管链接。
