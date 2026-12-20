# `hithink-finance db query`

## 特有前提

- 只读打开已存在的数据库，小结果才可直接读取 JSON。数据库被占用时等待维护完成后再查。

## 命令

```bash
hithink-finance db query --sql "<readonly sql>" --format json
```

## 参数

- 必填 `--sql <sql>`；大结果改用 `db export`。

## 特有错误与验收

- 不要执行写入、DDL、删除、外部函数或会改变状态的 SQL。
