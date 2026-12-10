// 一次仿真一个总结果的指标：scoreboard 记 mismatch，base_test 据此与 UVM 错误数一起判 PASS/FAIL
class dvstack_metrics;
  // 与 hdl/c/dvstack_c_plat.h 的 DV_STATUS_* 一一对应；-1 表示 C 侧从未回报
  localparam int C_STATUS_NONE    = -1;
  localparam int C_STATUS_RUNNING = 0;
  localparam int C_STATUS_PASS    = 1;
  localparam int C_STATUS_FAIL    = 2;

  static int unsigned mismatches = 0;
  static int unsigned compared = 0;
  // base_test 判完 PASS/FAIL 后写退出码；-1 表示没跑到 report_phase，退出路径按仿真器默认处理
  static int exit_status = -1;
  // C 辅助 case 经 dv_status() 回报的状态，由 dvstack_c_bridge_base 在线程结束后写入
  static int c_status = C_STATUS_NONE;

  static function void inc_mismatch(string id = "");
    mismatches++;
  endfunction

  static function void inc_compared();
    compared++;
  endfunction

  static function void set_c_status(int status);
    c_status = status;
  endfunction

  // case 名 <dut>_tp<nn>_<mm>_<kind>_<idx>：kind 段是 c 即 C 辅助 case（后缀形如 _c_01）
  static function bit is_c_case(string test_id);
    int n = test_id.len();
    if (n < 5) return 0;
    return test_id.substr(n - 5, n - 3) == "_c_";
  endfunction

  static function void reset();
    mismatches = 0;
    compared = 0;
    c_status = C_STATUS_NONE;
  endfunction
endclass
