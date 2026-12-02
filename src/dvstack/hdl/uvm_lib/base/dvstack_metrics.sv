// 一次仿真一个总结果的指标：scoreboard 记 mismatch，base_test 据此与 UVM 错误数一起判 PASS/FAIL
class dvstack_metrics;
  static int unsigned mismatches = 0;
  static int unsigned compared = 0;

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
