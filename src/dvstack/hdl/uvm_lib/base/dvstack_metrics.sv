// 一次仿真一个总结果的指标：scoreboard 记 mismatch，base_test 据此与 UVM 错误数一起判 PASS/FAIL
class dvstack_metrics;
  static int unsigned mismatches = 0;
  static int unsigned compared = 0;
  // base_test 判完 PASS/FAIL 后写退出码；-1 表示没跑到 report_phase，退出路径按仿真器默认处理
  static int exit_status = -1;

  static function void inc_mismatch(string id = "");
    mismatches++;
  endfunction

  static function void inc_compared();
    compared++;
  endfunction

  static function void reset();
    mismatches = 0;
    compared = 0;
  endfunction
endclass
