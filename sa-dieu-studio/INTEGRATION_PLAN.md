# Sa Dieu Studio — integration workspace

This branch isolates the Sa Dieu Studio work from the existing Story Studio main branch.

## Product goal
A Vietnamese, mobile-first, browser-based editor for Sa Dieu / Ha Nhan short animations. It should run in Chrome on Android, require no account, and keep the basic workflow usable without paid APIs.

## Integration strategy
Do not copy entire applications into one bundle. Integrate focused modules behind one project format and adapter interfaces.

| Module | Candidate | Planned role | License observed |
|---|---|---|---|
| Genre workflow / script / scene / asset concepts | wormsun/FunnyAnimationAssitant | screenplay, scene structure, characters, props, dialogue and subtitle workflow | Apache-2.0 |
| Character rigging / playback / audio timeline | UXCentury/open-bone | bones, weighted meshes, IK, reusable actions, lip sync and audio | MIT |
| Scene composition / keyframes / export ideas | rodolphe37/my-motion-studio | canvas composition, keyframe engine, transitions and media export | MIT |
| Android UX / actor packs / touch workflows | DonnC/kinetiframe | reference for phone-first controls, actor library and reusable pose packs | Apache-2.0 |
| Browser rigging fallback | iamgatz/Bone-2D | evaluate as an alternative rig editor/runtime, not bundled blindly | MIT |

## Architecture
- src/project: canonical project schema, migrations, import/export.
- src/editor: mobile-first editor shell, scene list, canvas and inspector.
- src/characters: actor library, expressions, pose/action packs and rig adapters.
- src/timeline: tracks for actor actions, dialogue, subtitles, SFX, music and camera.
- src/audio: browser speech preview and pluggable TTS/audio providers.
- src/render: preview and export adapters.
- src/adapters/openbone: optional rig runtime integration.
- src/adapters/motion: optional keyframe/scene integration.

## Non-negotiable constraints
- Preserve source notices and license files for every reused component.
- Audit transitive dependencies and bundled sample assets separately; code licenses do not grant rights to artwork, fonts, audio or character packs.
- No paid provider is required for basic project editing.
- Avoid bundling multiple complete editors; prefer a single shell with isolated adapters.
- Test touch interactions, memory use and video export on Android Chrome before claiming phone compatibility.

## Current status
- Research and source/license triage completed for the candidates above.
- Existing standalone Beta 0.1 prototype exists outside this branch; it is only a UI/interaction proof, not the final integrated engine.
- Next: scaffold the canonical project model and mobile editor, then integrate one rig runtime first. OpenBone is the leading candidate because it provides a reusable runtime and permissive MIT licensing.
