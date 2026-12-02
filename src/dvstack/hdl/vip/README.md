# hdl/vip — 可选协议 VIP（S3/S10 实现）

每个协议一个子目录，内含 agent（active/passive）与 filelist `<proto>.f`；在 `components.yaml` 登记为 `kind: vip`，用户在 `dv.toml [components].load` 中按需加载，未选的不进 filelist。
