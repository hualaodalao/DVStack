// plusarg 读取工具：用户代码不得直接写 $value$plusargs，统一经 cfg 对象取值
class dvstack_plusargs;
  static function bit get_str(string key, output string val);
    return $value$plusargs({key, "=%s"}, val);
  endfunction

  static function bit get_int(string key, output int unsigned val);
    return $value$plusargs({key, "=%d"}, val);
  endfunction

  // tb config yaml 的 plusargs: {KEY: v} 由 dv 传为 +DV_PA_<KEY>=<v>
  static function bit get_cfg_str(string key, output string val);
    return get_str({"DV_PA_", key}, val);
  endfunction

  static function bit get_cfg_int(string key, output int unsigned val);
    return get_int({"DV_PA_", key}, val);
  endfunction
endclass
