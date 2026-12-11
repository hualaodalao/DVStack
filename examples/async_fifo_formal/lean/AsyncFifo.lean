-- 异步 FIFO 写侧不变量（L2）的 Lean 4 证明 spike。
-- 建模宽度固定为 W=4（ADDR_W=3, DEPTH=8），与 formal 侧 ADDR_W=3 对齐。
-- bv_decide 是 bit-blasting，宽度必须固定 —— 这一点本身就是结论的一部分。
import Std.Tactic.BVDecide

namespace AsyncFifo

abbrev W := 4
abbrev G := 8
abbrev DEPTH : BitVec W := 8
abbrev DEPTHG : BitVec G := 8

def bit (b : Bool) : BitVec W := if b then 1 else 0

def bin2gray (b : BitVec W) : BitVec W := (b >>> 1) ^^^ b

def bin2 (g : BitVec W) : BitVec W :=
  bit (g.getLsbD 3) <<< 3 |||
  bit (xor (g.getLsbD 3) (g.getLsbD 2)) <<< 2 |||
  bit (xor (xor (g.getLsbD 3) (g.getLsbD 2)) (g.getLsbD 1)) <<< 1 |||
  bit (xor (xor (xor (g.getLsbD 3) (g.getLsbD 2)) (g.getLsbD 1)) (g.getLsbD 0))

/-- RTL 里的 `{~g[3:2], g[1:0]}` --/
def invertTop2 (g : BitVec W) : BitVec W :=
  (~~~(g >>> 2) &&& 3) <<< 2 ||| (g &&& 3)

def low (a : BitVec G) : BitVec W := a.truncate W

-- bv_decide 不能穿过函数应用里的 ite，先把它们推出来。
-- simp 会把 `ite (c = true)` 规范化成 `bif`，两种形式都要给。
theorem bin2gray_ite (c : Bool) (a b : BitVec W) :
    bin2gray (if c then a else b) = if c then bin2gray a else bin2gray b := by
  cases c <;> rfl

theorem bin2gray_bif (c : Bool) (a b : BitVec W) :
    bin2gray (bif c then a else b) = bif c then bin2gray a else bin2gray b := by
  cases c <;> rfl

theorem bin2_ite (c : Bool) (a b : BitVec W) :
    bin2 (if c then a else b) = if c then bin2 a else bin2 b := by
  cases c <;> rfl

theorem bin2_bif (c : Bool) (a b : BitVec W) :
    bin2 (bif c then a else b) = bif c then bin2 a else bin2 b := by
  cases c <;> rfl

theorem invertTop2_ite (c : Bool) (a b : BitVec W) :
    invertTop2 (if c then a else b) = if c then invertTop2 a else invertTop2 b := by
  cases c <;> rfl

theorem invertTop2_bif (c : Bool) (a b : BitVec W) :
    invertTop2 (bif c then a else b) = bif c then invertTop2 a else invertTop2 b := by
  cases c <;> rfl

theorem ite_eq_true_bif (c : Bool) (a b : BitVec W) :
    (if c = true then a else b) = bif c then a else b := by
  cases c <;> rfl

/-- 8 个 RTL 寄存器 + 6 个 ghost 绝对指针。
    ghost 只用于证明：模 16 的差值 8 同时表示「领先 8」和「落后 8」，
    DEPTH = 2^(W-1) 正好落在歧义点上，纯模差不变量不归纳。
    模 256 的差值 ≤ 8 没有歧义，所以把顺序关系写在 ghost 上。 --/
structure State where
  wptrBin  : BitVec W
  wptrGray : BitVec W
  wq1      : BitVec W
  wq2      : BitVec W
  rptrBin  : BitVec W
  rptrGray : BitVec W
  rq1      : BitVec W
  rq2      : BitVec W
  wAbs     : BitVec G
  wq1Abs   : BitVec G
  wq2Abs   : BitVec G
  rAbs     : BitVec G
  rq1Abs   : BitVec G
  rq2Abs   : BitVec G

def fullCond (s : State) : Bool := s.wptrGray == invertTop2 s.wq2
def emptyCond (s : State) : Bool := s.rptrGray == s.rq2

/-- 一个全局步：wEdge / rEdge 标记该步是否发生对应时钟沿。
    两侧同沿时写域采样的是步进前的 rptrGray（两种合法行为之一）。 --/
def next (s : State) (wEdge rEdge wvalid rvalid : Bool) : State :=
  let wrEn := wvalid && !(fullCond s)
  let rdEn := rvalid && !(emptyCond s)
  let wptrBin' := bif wrEn then s.wptrBin + 1 else s.wptrBin
  let rptrBin' := bif rdEn then s.rptrBin + 1 else s.rptrBin
  let wAbs' := bif wrEn then s.wAbs + 1 else s.wAbs
  let rAbs' := bif rdEn then s.rAbs + 1 else s.rAbs
  { wptrBin  := bif wEdge then wptrBin' else s.wptrBin
    wptrGray := bif wEdge then bin2gray wptrBin' else s.wptrGray
    wq1      := bif wEdge then s.rptrGray else s.wq1
    wq2      := bif wEdge then s.wq1 else s.wq2
    rptrBin  := bif rEdge then rptrBin' else s.rptrBin
    rptrGray := bif rEdge then bin2gray rptrBin' else s.rptrGray
    rq1      := bif rEdge then s.wptrGray else s.rq1
    rq2      := bif rEdge then s.rq1 else s.rq2
    wAbs     := bif wEdge then wAbs' else s.wAbs
    wq1Abs   := bif wEdge then s.rAbs else s.wq1Abs
    wq2Abs   := bif wEdge then s.wq1Abs else s.wq2Abs
    rAbs     := bif rEdge then rAbs' else s.rAbs
    rq1Abs   := bif rEdge then s.wAbs else s.rq1Abs
    rq2Abs   := bif rEdge then s.rq1Abs else s.rq2Abs }

def init : State := ⟨0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0⟩

/-- 归纳不变量：ghost 与 RTL 寄存器低位一致 + 真实顺序关系。 --/
structure Inv (s : State) : Prop where
  wptrGray_ok  : s.wptrGray = bin2gray s.wptrBin
  rptrGray_ok  : s.rptrGray = bin2gray s.rptrBin
  wq1_gray     : s.wq1 = bin2gray (bin2 s.wq1)
  wq2_gray     : s.wq2 = bin2gray (bin2 s.wq2)
  rq1_gray     : s.rq1 = bin2gray (bin2 s.rq1)
  rq2_gray     : s.rq2 = bin2gray (bin2 s.rq2)
  wAbs_n       : low s.wAbs = s.wptrBin
  rAbs_n       : low s.rAbs = s.rptrBin
  wq1Abs_n     : low s.wq1Abs = bin2 s.wq1
  wq2Abs_n     : low s.wq2Abs = bin2 s.wq2
  rq1Abs_n     : low s.rq1Abs = bin2 s.rq1
  rq2Abs_n     : low s.rq2Abs = bin2 s.rq2
  occ_w        : s.wAbs - s.wq2Abs ≤ DEPTHG
  occ_w1       : s.wAbs - s.wq1Abs ≤ DEPTHG
  wq1_ahead    : s.wq1Abs - s.wq2Abs ≤ DEPTHG
  wq1_behind_r : s.rAbs - s.wq1Abs ≤ DEPTHG
  wq2_behind_r : s.rAbs - s.wq2Abs ≤ DEPTHG
  occ_r        : s.rq2Abs - s.rAbs ≤ DEPTHG
  occ_r1       : s.rq1Abs - s.rAbs ≤ DEPTHG
  rq1_ahead    : s.rq1Abs - s.rq2Abs ≤ DEPTHG
  rq1_behind_w : s.wAbs - s.rq1Abs ≤ DEPTHG
  rq2_behind_w : s.wAbs - s.rq2Abs ≤ DEPTHG
  occ_true     : s.wAbs - s.rAbs ≤ DEPTHG

-- ============ 关键引理：full 判据 ⟺ 占用量等于 DEPTH ============
theorem full_iff_occ (wb wq2 : BitVec W)
    (hw : bin2gray (bin2 wq2) = wq2) :
    (bin2gray wb == invertTop2 wq2) = (wb - bin2 wq2 == DEPTH) := by
  simp only [bin2gray, bin2, bit, invertTop2] at hw ⊢
  bv_decide

/-- ghost 差值 ≤ DEPTH 时，截断后的 RTL 差值就是同一个数。 --/
theorem narrow_le_of_wide (a b : BitVec G) (x y : BitVec W)
    (ha : low a = x) (hb : low b = y) (h : a - b ≤ DEPTHG) : x - y ≤ DEPTH := by
  simp only [low, BitVec.truncate] at *
  bv_decide

theorem inv_init : Inv init := by
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩ <;> decide

theorem inv_next (s : State) (wEdge rEdge wvalid rvalid : Bool) (h : Inv s) :
    Inv (next s wEdge rEdge wvalid rvalid) := by
  rcases s with ⟨wb, wg, w1, w2, rb, rg, r1, r2, wa, w1a, w2a, ra, r1a, r2a⟩
  rcases h with ⟨h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12,
                  h13, h14, h15, h16, h17, h18, h19, h20, h21, h22, h23⟩
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  all_goals
    simp only [next, fullCond, emptyCond, bin2, bin2gray, bit, invertTop2, low,
               BitVec.truncate] at *
    bv_decide

inductive Reachable : State → Prop
  | init : Reachable init
  | next (s : State) (wEdge rEdge wvalid rvalid : Bool) :
      Reachable s → Reachable (AsyncFifo.next s wEdge rEdge wvalid rvalid)

/-- 连续 k 次写、读侧不动。 --/
def writes : Nat → State → State
  | 0, s => s
  | k + 1, s => writes k (next s true false true false)

def reads : Nat → State → State
  | 0, s => s
  | k + 1, s => reads k (next s false true false true)

theorem writes_reachable : ∀ k s, Reachable s → Reachable (writes k s) := by
  intro k
  induction k with
  | zero => intro s h; exact h
  | succ k ih => intro s h; exact ih _ (Reachable.next s true false true false h)

theorem reads_reachable : ∀ k s, Reachable s → Reachable (reads k s) := by
  intro k
  induction k with
  | zero => intro s h; exact h
  | succ k ih => intro s h; exact ih _ (Reachable.next s false true false true h)

/-- 写满 8 项。 --/
def fill (k : Nat) : State := writes k init

theorem fill_reachable : ∀ k, Reachable (fill k) :=
  fun k => writes_reachable k init Reachable.init

/-- 变异腿：把 L2 写成 `≤ DEPTH - 1` 是假命题。
    Lean 不会替你找反例 —— 必须自己构造 witness 并证明它可达。 --/
theorem L2_mutated_false :
    ¬ (∀ s, Reachable s → s.wptrBin - bin2 s.wq2 ≤ DEPTH - 1) := by
  intro h
  have hbad : (fill 8).wptrBin - bin2 (fill 8).wq2 ≤ DEPTH - 1 := h (fill 8) (fill_reachable 8)
  revert hbad
  decide

/-- 写指针回绕到 0、读指针到 10 而已同步的写指针仍是 0 的可达状态。 --/
def trap : State :=
  reads 2 (writes 3 (reads 2 (writes 12 (reads 9 (writes 8 init)))))

theorem trap_reachable : Reachable trap :=
  reads_reachable 2 _ (writes_reachable 3 _
    (reads_reachable 2 _ (writes_reachable 12 _
      (reads_reachable 9 _ (writes_reachable 8 _ Reachable.init)))))

set_option maxRecDepth 2000000 in
/-- SVA 里 `(bin2(rq2_wptr) - rptr_bin) <= DEPTH` 的 DEPTH 是 32 位 int，
    两个 4 位操作数会先零扩展到 32 位再相减，和这里的模差不是同一个命题：
    读指针领先同步写指针时，扩展后相减得到巨大无符号数。
    PDR 正是踩到这个才在 step 41 报 a_no_underflow 失败。 --/
theorem sva_width_trap :
    ¬ ((bin2 trap.rq2).zeroExtend 32 - trap.rptrBin.zeroExtend 32 ≤ (8 : BitVec 32)) := by
  decide

set_option maxRecDepth 2000000 in
/-- 同一个状态，模差表述成立 —— 差值 6 ≤ DEPTH。 --/
theorem trap_modular_ok : bin2 trap.rq2 - trap.rptrBin ≤ DEPTH := by
  decide

theorem inv_of_reachable (s : State) (hr : Reachable s) : Inv s := by
  induction hr with
  | init => exact inv_init
  | next s wEdge rEdge wvalid rvalid _ ih => exact inv_next s wEdge rEdge wvalid rvalid ih

/-- 目标性质 L2：写侧观察到的占用量恒 ≤ DEPTH（对应 SVA 的 a_no_overflow）。 --/
theorem L2_no_overflow (s : State) (hr : Reachable s) :
    s.wptrBin - bin2 s.wq2 ≤ DEPTH :=
  narrow_le_of_wide s.wAbs s.wq2Abs s.wptrBin (bin2 s.wq2)
    (inv_of_reachable s hr).wAbs_n (inv_of_reachable s hr).wq2Abs_n
    (inv_of_reachable s hr).occ_w

/-- 目标性质 L3：读侧已同步的写指针领先读指针不超过 DEPTH。
    注意 SVA 侧写成 `bin2(rq2) >= rptr_bin` 的无符号比较不是不变量，
    指针回绕后即失效；这里必须用模差。 --/
theorem L3_no_underflow (s : State) (hr : Reachable s) :
    bin2 s.rq2 - s.rptrBin ≤ DEPTH :=
  narrow_le_of_wide s.rq2Abs s.rAbs (bin2 s.rq2) s.rptrBin
    (inv_of_reachable s hr).rq2Abs_n (inv_of_reachable s hr).rAbs_n
    (inv_of_reachable s hr).occ_r


end AsyncFifo
