namespace NodNatOrderReference

#print Nat
#print Nat.le
#print Nat.lt
#print GT.gt

def zero : Nat := Nat.zero
def one : Nat := Nat.succ zero
def two : Nat := Nat.succ one
def three : Nat := Nat.succ two
def four : Nat := Nat.succ three
def five : Nat := Nat.succ four
def six : Nat := Nat.succ five
def seven : Nat := Nat.succ six

example : five = (5 : Nat) := rfl
example : seven = (7 : Nat) := rfl
example : ((7 : Nat) > 5) = ((5 : Nat) < 7) := rfl
example : ((5 : Nat) < 7) = (Nat.succ 5 ≤ 7) := rfl
example : (Nat.succ 5 ≤ 7) = ((6 : Nat) ≤ 7) := rfl

theorem six_le_six : (6 : Nat) ≤ 6 :=
  @Nat.le.refl 6

theorem six_le_seven : (6 : Nat) ≤ 7 :=
  @Nat.le.step 6 6 six_le_six

theorem seven_gt_five : (7 : Nat) > 5 :=
  @Nat.le.step 6 6 (@Nat.le.refl 6)

theorem seven_gt_five_from_constructors : seven > five :=
  @Nat.le.step six six (@Nat.le.refl six)

example : ¬ ((5 : Nat) > 7) := by decide
example : ¬ ((7 : Nat) > 7) := by decide

#check ((7 : Nat) > 5)
#check @Nat.le.refl 6
#check @Nat.le.step 6 6 (@Nat.le.refl 6)

set_option pp.explicit true in
#print seven_gt_five

#print axioms seven_gt_five
#print axioms seven_gt_five_from_constructors

end NodNatOrderReference
