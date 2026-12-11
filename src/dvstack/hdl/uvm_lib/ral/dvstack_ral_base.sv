// 寄存器模型接入：模型/适配器/映射的装配流程在基类固化，用户只实现 create_* 与 apply_mapping()
// 模型来源不限（外部工具生成的 uvm_reg 包），只要 create_model() 返回带 default_map 的 uvm_reg_block
class dvstack_ral_base extends uvm_component;
  `uvm_component_utils(dvstack_ral_base)

  uvm_reg_block      model;
  uvm_reg_map        map;
  uvm_reg_adapter    adapter;
  uvm_sequencer_base sqr;
  bit                backdoor = 1'b0;

  function new(string name = "ral", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    model = create_model();
    if (model == null) `uvm_fatal("DVSTACK_RAL", "create_model() returned null")
    adapter = create_adapter();
    if (adapter == null) `uvm_fatal("DVSTACK_RAL", "create_adapter() returned null")
    if (!model.is_locked()) model.lock_model();
    map = model.default_map;
    if (map == null) `uvm_fatal("DVSTACK_RAL", "model has no default_map; the generated block must call create_map()")
    model.reset();
  endfunction

  // sequencer 放 connect_phase 装配：RAL 组件可能被 env 先于总线 agent 创建
  function void connect_phase(uvm_phase phase);
    sqr = get_sequencer();
    if (sqr == null) `uvm_fatal("DVSTACK_RAL", "get_sequencer() returned null")
    map.set_sequencer(sqr, adapter);
    map.set_auto_predict(1);
    if (backdoor) begin
`ifdef DVSTACK_NO_HDL_BACKDOOR
      `uvm_fatal("DVSTACK_RAL", "当前后端不支持 HDL backdoor：uvm_hdl 走 DPI，UVM_NO_DPI 下只有 fatal stub")
`else
      model.set_hdl_path_root(get_hdl_path_root());
`endif
    end
    apply_mapping();
  endfunction

  // 用户 hook：实例化外部生成的寄存器模型（new + build）
  virtual function uvm_reg_block create_model();
    return null;
  endfunction

  // 用户 hook：reg 访问 <-> 总线事务的适配器
  virtual function uvm_reg_adapter create_adapter();
    return null;
  endfunction

  // 用户 hook：frontdoor 走的总线 sequencer
  virtual function uvm_sequencer_base get_sequencer();
    return null;
  endfunction

  // 用户 hook：backdoor=1 时的 HDL 路径根
  virtual function string get_hdl_path_root();
    return "";
  endfunction

  // 用户 hook：装配后的补充映射（check_on_read、额外 map、hdl path 等）
  virtual function void apply_mapping();
  endfunction

  // 生成工具常把 default_map 建成 UVM_NO_ENDIAN（peakrdl-uvm 就是），1800.2 下任何物理地址计算都报
  // MAPNOENDIANESS 并把全部寄存器塌到同一地址；这里在 lock_model 之前补一个显式字节序。
  // 寄存器宽度 = 总线宽度时大小端无差别；跨多拍访问时字节序由调用方按总线协议给。
  function void set_map_endianness(uvm_reg_block blk, uvm_endianness_e endian, bit byte_addressing = 1'b1);
    uvm_reg_map m = (blk == null) ? null : blk.default_map;
    if (m == null || m.get_endian(UVM_NO_HIER) != UVM_NO_ENDIAN) return;
    m.configure(blk, m.get_base_addr(UVM_NO_HIER), m.get_n_bytes(UVM_NO_HIER), endian, byte_addressing);
  endfunction
endclass
