// C 控制通道的抽象基类。uvm_lib 里不能出现 DPI import：package 级 import 即使从不调用也会强制
// 链接符号，class 级 import 在 Verilator 上是语法错误。实现类由 dv build 生成到
// build/<dut>/<cfg>/dvstack_c_ctrl_pkg.sv。
//
// 句柄放类内静态变量而不是包级变量：包级变量在没有 c_cases/<dut> 的仓库里从未被赋值，
// 仿真器会把它常量折叠成 VlNull，桥里的虚调用直接编译失败。
class dvstack_c_ctrl_base;
  static dvstack_c_ctrl_base handle = null;

  static function dvstack_c_ctrl_base get();
    return handle;
  endfunction

  static function void set(dvstack_c_ctrl_base h);
    handle = h;
  endfunction

  // 启动 C 线程并跑 entry（=<case>_main）
  virtual function void start(string entry);
  endfunction

  // 取一个待处理请求：0 无请求 / 1 写 / 2 读
  virtual function int poll(output int unsigned addr, output int unsigned data);
    return 0;
  endfunction

  // 回填读数据并唤醒 C 线程
  virtual function void done(int unsigned rdata);
  endfunction

  // C 侧 dv_status() 回报的状态：-1 未回报
  virtual function int status();
    return -1;
  endfunction

  virtual function int finished();
    return 0;
  endfunction

  // C 入口返回值；入口名不在分发表里时为 -1
  virtual function int rc();
    return 0;
  endfunction
endclass
