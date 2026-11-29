// Compile-time regressions for the generated command and event contracts.
import { call, subscribe, listenNative, native } from "./api";
import type { InitialState } from "../../packages/protocol";

const readState = () => call("state.get");
type Equal<A, B> = (<T>() => T extends A ? 1 : 2) extends (<T>() => T extends B ? 1 : 2) ? true : false;
type Expect<T extends true> = T;
export type StateResult = Expect<Equal<Awaited<ReturnType<typeof readState>>, InitialState>>;

function verifyContracts() {
  // @ts-expect-error Command names come from the protocol.
  void call("translations.single");
  // @ts-expect-error The caller cannot invent command parameters.
  void call("games.select", { pid: 42 });
  // @ts-expect-error Window actions require their declared value.
  void native.window("pin", "true");
  // @ts-expect-error A required native argument cannot be omitted.
  void native.window("open_game_directory");
  // @ts-expect-error Unknown native actions cannot bypass the contract.
  void native.window("unknown_action");
  void subscribe((...[name, payload]) => {
    if (name === "game_status") {
      const running: boolean = payload.running;
      // @ts-expect-error Event payloads follow their discriminant.
      const message: string = payload.message;
      return { running, message };
    }
  });
  void listenNative("navigate", event => {
    const page: string = event.payload;
    // @ts-expect-error Native event names also determine their payload.
    const wrong: number = event.payload;
    return { page, wrong };
  });
}
void verifyContracts;
