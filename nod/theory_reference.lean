namespace NodReference

structure Box where
  A : Type
  value : A

def makeBox (A : Type) (value : A) : Box :=
  { A := A, value := value }

example : Sort 2 := Box
example : (makeBox Nat 3).A = Nat := rfl
example : (makeBox Nat 3).value = (3 : Nat) := rfl

inductive Truth : Prop where
  | intro

structure PackedProof where
  p : Prop
  h : p

namespace StructContracts

abbrev Identity := (T : Type) → T → T
abbrev RenamedIdentity := (A : Type) → A → A

def identity (T : Type) (x : T) : T := x

example : Sort 2 := Identity
example : Identity := identity
example : Identity = RenamedIdentity := rfl
example (T : Type) (x : T) : identity T x = x := rfl

abbrev Predicate (A : Type) := A → Prop

structure Specification where
  A : Type
  b : Predicate A

abbrev B (spec : Specification) := Predicate spec.A
abbrev H (spec : Specification) := (x : spec.A) → spec.b x

inductive Universal (spec : Specification) : Prop where
  | intro (h : H spec)

inductive Existential (spec : Specification) : Prop where
  | intro (witness : spec.A) (h : spec.b witness)

def always (_ : Nat) : Prop := Truth
theorem truthAt (_ : Nat) : Truth := Truth.intro
def naturalSpecification : Specification := { A := Nat, b := always }

example : Sort 2 := Specification
example : B naturalSpecification := always
example : H naturalSpecification := truthAt
example : Universal naturalSpecification := .intro truthAt
example : Existential naturalSpecification := .intro (3 : Nat) Truth.intro

def packedPredicate (x : PackedProof) : Prop := x.p
theorem packedEvidence (x : PackedProof) : x.p := x.h
def packedSpecification : Specification := { A := PackedProof, b := packedPredicate }

example : H packedSpecification := packedEvidence
example : Universal packedSpecification := .intro packedEvidence
example : Existential packedSpecification :=
  .intro { p := Truth, h := Truth.intro } Truth.intro

def never (_ : Nat) : Prop := False
def falseSpecification : Specification := { A := Nat, b := never }

example : Prop := Universal falseSpecification
example : Prop := Existential falseSpecification

theorem falseUniversalHasNoEvidence (h : Universal falseSpecification) : False := by
  cases h with
  | intro evidence => exact evidence (0 : Nat)

theorem falseExistentialHasNoEvidence (h : Existential falseSpecification) : False := by
  cases h with
  | intro _ evidence => exact evidence

theorem universalIff (spec : Specification) :
    Universal spec ↔ (∀ x : spec.A, spec.b x) := by
  constructor
  · intro h
    cases h with
    | intro evidence => exact evidence
  · intro evidence
    exact .intro evidence

theorem existentialIff (spec : Specification) :
    Existential spec ↔ (∃ x : spec.A, spec.b x) := by
  constructor
  · intro h
    cases h with
    | intro witness evidence => exact ⟨witness, evidence⟩
  · intro h
    rcases h with ⟨witness, evidence⟩
    exact .intro witness evidence

theorem introduceUniversal (p : Specification) (h : H p) : Universal p :=
  Universal.intro h

example : Universal naturalSpecification :=
  introduceUniversal naturalSpecification truthAt

example : Universal packedSpecification :=
  introduceUniversal packedSpecification packedEvidence

end StructContracts

namespace MethodContracts

structure Display where
  text : Unit → String

structure Label where
  value : String

def labelText (label : Label) (_ : Unit) : String := label.value
def asDisplay (label : Label) : Display := { text := labelText label }

example : (asDisplay { value := "label" }).text () = "label" := rfl

end MethodContracts

namespace TypeLayouts

inductive Natural : Type where
  | zero
  | successor (previous : Natural)

structure ZeroLayout where

structure SuccessorLayout where
  currentNat : Natural

def zeroValue (_ : ZeroLayout) : Natural := .zero
def successorValue (layout : SuccessorLayout) : Natural :=
  .successor layout.currentNat

def one : Natural := successorValue { currentNat := zeroValue {} }

example : one = Natural.successor Natural.zero := rfl
example : Natural.zero ≠ Natural.successor Natural.zero := by
  intro equality
  cases equality

def add : Natural → Natural → Natural
  | .zero, right => right
  | .successor previous, right => .successor (add previous right)

def subtract : Natural → Natural → Natural
  | left, .zero => left
  | .zero, .successor _ => .zero
  | .successor left, .successor right => subtract left right

def multiply : Natural → Natural → Natural
  | .zero, _ => .zero
  | .successor previous, right => add right (multiply previous right)

def toNat : Natural → Nat
  | .zero => 0
  | .successor previous => toNat previous + 1

def ofNat : Nat → Natural
  | 0 => .zero
  | n + 1 => .successor (ofNat n)

theorem toNatAdd (left right : Natural) :
    toNat (add left right) = toNat left + toNat right := by
  induction left with
  | zero => simp [add, toNat]
  | successor previous ih =>
    simp [add, toNat, ih, Nat.add_comm, Nat.add_left_comm]

example : toNat (add (ofNat 2) (ofNat 3)) = 5 := rfl
example : toNat (subtract (ofNat 2) (ofNat 3)) = 0 := rfl
example : toNat (subtract (ofNat 5) (ofNat 3)) = 2 := rfl
example : toNat (multiply (ofNat 2) (ofNat 3)) = 6 := rfl

inductive Choice (P Q : Prop) : Prop where
  | left (h : P)
  | right (h : Q)

structure LeftLayout (P : Prop) where
  left : P

structure RightLayout (Q : Prop) where
  right : Q

theorem fromLeft (layout : LeftLayout P) : Choice P Q :=
  .left layout.left

theorem fromRight (layout : RightLayout Q) : Choice P Q :=
  .right layout.right

example : Choice Truth False := fromLeft ⟨Truth.intro⟩

theorem choiceIff (P Q : Prop) : Choice P Q ↔ P ∨ Q := by
  constructor
  · intro evidence
    cases evidence with
    | left h => exact Or.inl h
    | right h => exact Or.inr h
  · intro evidence
    cases evidence with
    | inl h => exact Choice.left h
    | inr h => exact Choice.right h

end TypeLayouts

end NodReference
