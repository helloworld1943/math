namespace NodNatBoundReference

theorem zero_rule (n : Nat) : 0 ≤ n :=
  Nat.zero_le n

theorem lift_rule (n m : Nat) (h : n ≤ m) : Nat.succ n ≤ Nat.succ m :=
  Nat.succ_le_succ h

theorem every_nat_add_two_ge_one (n : Nat) : n + 2 ≥ 1 :=
  lift_rule 0 (Nat.succ n) (zero_rule (Nat.succ n))

example (n : Nat) : n + 2 = Nat.succ (Nat.succ n) := rfl

#check every_nat_add_two_ge_one
#print axioms zero_rule
#print axioms lift_rule
#print axioms every_nat_add_two_ge_one

end NodNatBoundReference
