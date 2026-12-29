// Never resolve imports from the project or load its tsconfig, Vite plugins or scripts.
import {readFileSync} from "node:fs";
import {routeMap} from "./route_map.mjs";

const input = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(routeMap(input)));
