"""Additional contract fixtures; execution happens only inside Docker."""
import importlib.util
from pathlib import Path
CONTRACTS = {
  "py-sft-10": "assert stable_unique(None)==[]\nassert stable_unique([3,1,3,2,1])==[3,1,2]\nx=[9,8,9];assert stable_unique(x)==[9,8] and x==[9,8,9]",
  "py-sft-11": "assert remove_none(None)==[]\na=[None,0,False,\"\",None,3];assert remove_none(a)==[0,False,\"\",3] and a==[None,0,False,\"\",None,3]\nassert remove_none([None,None])==[]",
  "py-sft-12": "assert parse_port(\" 443 \")==443\nassert parse_port(\"00080\")==80\nassert parse_port(\"0\") is None\nassert parse_port(\"65536\") is None\nassert parse_port(\"+42\") is None\nassert parse_port(\"４２\") is None\nassert parse_port(True) is None",
  "py-sft-13": "assert clamp_int(5,0,10)==5\nassert clamp_int(-2,0,10)==0\nassert clamp_int(12,0,10)==10\nassert clamp_int(True,0,10) is None\nassert clamp_int(1.0,0,10) is None\ntry: clamp_int(3,5,4);assert False\nexcept ValueError: pass",
  "py-sft-14": "d={\"a\":{\"b\":None,\"c\":7},\"x\":4}\nassert safe_get_nested(d,[\"a\",\"b\"],99) is None\nassert safe_get_nested(d,[\"a\",\"c\"])==7\nassert safe_get_nested(d,[\"a\",\"z\"],99)==99\nassert safe_get_nested(d,[\"x\",\"z\"],99)==99\nassert safe_get_nested(d,[]) is d",
  "py-sft-15": "a={\"enabled\":True,\"id\":1};b={\"enabled\":False,\"id\":2}\nassert partition_status(None)==([],[])\nassert partition_status([a,{\"enabled\":1},b,{\"enabled\":None},None])==([a],[b])\nassert partition_status([a,a,b])==([a,a],[b])",
  "py-sft-16": "from datetime import date\nassert parse_iso_date(\"2024-02-29\")==date(2024,2,29)\nassert parse_iso_date(\"2023-02-29\") is None\nassert parse_iso_date(\"2024-2-09\") is None\nassert parse_iso_date(\" 2024-01-01\") is None\nassert parse_iso_date(None) is None",
  "py-sft-17": "assert is_safe_relative(\"docs/readme.md\")\nassert is_safe_relative(\"a/b/c\")\nassert not is_safe_relative(\"../secret\")\nassert not is_safe_relative(\"a/../b\")\nassert not is_safe_relative(\"/etc/passwd\")\nassert not is_safe_relative(\"a//b\")\nassert not is_safe_relative(\"a\\\\b\")\nassert not is_safe_relative(None)",
  "py-sft-18": "a={\"x\":1,\"y\":2};b={\"y\":None,\"z\":3}\nassert merge_defaults(a,b)=={\"x\":1,\"y\":None,\"z\":3}\nassert a=={\"x\":1,\"y\":2} and b=={\"y\":None,\"z\":3}\nassert merge_defaults(None,None)=={}\nassert merge_defaults({\"x\":1},None)=={\"x\":1}",
  "py-sft-19": "assert count_nonempty_lines(None)==0\nassert count_nonempty_lines(\"\")==0\nassert count_nonempty_lines(\"a\\n \\nb\\r\\n\\tc\") == 3\nassert count_nonempty_lines(\" \\n\\t\")==0",
  "py-sft-20": "assert sum_cents(None)==0\nassert sum_cents([100,2,-3,True,False,2.0,\"5\"])==99\nassert sum_cents([])==0",
  "py-sft-21": "a={\"id\":1,\"v\":\"old\"};b={\"id\":1,\"v\":\"new\"};c={\"id\":2}\nassert last_by_key(None,\"id\")=={}\nassert last_by_key([a,None,c,b,{\"x\":4}],\"id\")=={1:b,2:c}\nassert a[\"v\"]==\"old\""
}

def verify(case_id, source, docker="docker", timeout=45):
    spec = importlib.util.spec_from_file_location("josue_expansion_contracts",
                    Path(__file__).with_name("expansion_contracts.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Reuse existing Docker runner, which rejects unknown IDs.
    module.CONTRACTS.update(CONTRACTS)
    return module.verify(case_id, source, docker=docker, timeout=timeout)
