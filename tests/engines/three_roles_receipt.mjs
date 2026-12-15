// The materials greenware-three's receipt page binds for tests/engines/test_role_bindings.py: ?colours=<json>.
import { materials } from "./three_roles.mjs";

export default materials(JSON.parse(new URL(import.meta.url).searchParams.get("colours")));
