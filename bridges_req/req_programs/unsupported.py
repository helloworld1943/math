"""Explicit fail-closed boundaries, never oracle-backed acceptance."""

from . import register


@register("Req_Define Req_DependentFunctionType Req_Abstract Req_RequiredMethod Req_SchemaParameter "
          "Req_ContractParameter Req_Implements Req_Check Req_Match Req_Case Req_Protected",
          concepts=("unimplemented dependent conversion", "unimplemented proof totality",
                    "unimplemented structural abstract dispatch", "unimplemented exhaustive narrowing"),
          services=(), supported=False)
class Unsupported:
    @staticmethod
    def validate(e, f):
        e.fail(f, f"{f.predicate} has no complete independent semantic implementation", "unsupported")
