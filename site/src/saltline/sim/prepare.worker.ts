// One character's load-time preparation off the main thread.
import { prepare } from './prepare.ts';
import type { CharacterSource } from './cage.ts';

addEventListener('message', (event: MessageEvent<CharacterSource>) => postMessage(prepare(event.data)));
