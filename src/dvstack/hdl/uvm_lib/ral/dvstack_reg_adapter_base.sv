// reg 访问 <-> 总线事务适配器基类；provides_responses=0 时 uvm_reg_map 复用 driver 拿到的同一个 item，
// 所以总线 driver 必须在 drive_item(req) 里把响应（读数据/错误）写回 req
class dvstack_reg_adapter_base #(type BUS_TXN = uvm_sequence_item) extends uvm_reg_adapter;
  `uvm_object_utils(dvstack_reg_adapter_base #(BUS_TXN))

  function new(string name = "reg_adapter");
    super.new(name);
    provides_responses = 0;
    supports_byte_enable = 0;
  endfunction

  virtual function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);
    BUS_TXN txn;
    txn = create_txn(rw);
    if (txn == null) `uvm_fatal("DVSTACK_RAL", "create_txn() returned null")
    return txn;
  endfunction

  virtual function void bus2reg(uvm_sequence_item bus_item, ref uvm_reg_bus_op rw);
    BUS_TXN txn;
    if (!$cast(txn, bus_item)) begin
      `uvm_fatal("DVSTACK_RAL", $sformatf("bus item %s is not the expected bus transaction type",
                                           bus_item.get_type_name()))
    end
    fill_op(txn, rw);
  endfunction

  // 用户 hook：按一次总线访问造事务（方向/地址/写数据）
  virtual function BUS_TXN create_txn(const ref uvm_reg_bus_op rw);
    return null;
  endfunction

  // 用户 hook：把总线响应填回 rw（读数据、status）
  virtual function void fill_op(BUS_TXN txn, ref uvm_reg_bus_op rw);
  endfunction
endclass
