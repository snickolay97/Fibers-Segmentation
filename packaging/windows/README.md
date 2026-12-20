# SoLoData for Windows x64

## Installing and updating

Close SoLoData and back up projects first. Run the full setup under the existing Windows account for a fresh installation or an upgrade from 0.2.0 and earlier. Select CUDA in full setup if required. Only the optional CUDA component downloads libraries. No model weights are bundled. Keep the previous installation directory and its files.

The compact update repairs this release or upgrades an existing compatible installation. It checks the registered and executable versions, installation path, shared file hashes and optional CUDA file sizes before writing the application. It does not install Python, add CUDA, fetch packages or change a user-selected external interpreter. If the checks fail, use the full installer for the desired version. Downgrades are blocked. User data stays in `%LOCALAPPDATA%\SoLoData\UserData`.

The launcher and Windows registration keep their original identities. The package directory is tied to the runtime instead of the application revision. A compatible update reuses that directory. Older project settings pointing at the bundled worker resolve to the current bundled worker. The previous installation's downloaded weights are still searched. If CUDA is unavailable, select CPU explicitly or add CUDA with full setup.

## Building

Run PowerShell 7 from the Git root with the tested Python 3.11 environment in `.venv`, .NET Framework x64 and Inno Setup 7. Use a new short build path. Supply the approved standalone baseline (runtime and sam-workers), the verified wheel directory and the path to ISCC.exe. These external build inputs are not in Git. The baseline fingerprint, seven wheel digests and final inventory fingerprint are pinned in [Build-Runtime.py](Build-Runtime.py). The wheel directory also contains `verified.json`, an array of the four PyTorch wheel records with file, sha256, bytes and url.

```powershell
$win = './packaging/windows'
$revision = git rev-parse HEAD
& "$win/Stage-Application.ps1" -Revision $revision -Build $build -BaseRuntime $base -Wheels $wheels
& "$win/Compile.ps1" -Build $build -Compiler $iscc -CheckOnly
& "$win/Compile.ps1" -Build $build -Compiler $iscc -PatchOnly -CheckOnly
& "$win/Compile.ps1" -Build $build -Compiler $iscc
& "$win/Compile.ps1" -Build $build -Compiler $iscc -PatchOnly
```

The application version in `src/__init__.py` controls the launcher and installer versions. Export a reviewed Git commit. Keep test and production packages separate. Only distribute the files in `package` and `patch` after checking the generated SHA-256 values. The default build is unsigned.

## Maintaining the update path

For compatible releases keep the Windows AppId, data location, launcher name, runtime ID and existing module paths. Review removed or renamed files before offering a compact update. If dependencies, worker layout or the file set are incompatible, assign a new runtime ID and raise the compact package's minimum version. Require full setup for that transition. Do not reuse a runtime directory for a different dependency set.

Before distribution test a fresh install, the last supported full upgrade, repair, refusal of an incompatible runtime, rollback after a verification failure, a newer compatible update, downgrade rejection and uninstall with disposable profiles. Use `-TestChannel` only in a private test folder. It selects a separate AppId and disables shortcuts. Use `-FaultTest` only with `-TestChannel -PatchOnly` to force a verification failure. Exit code 11 marks a failed post-install verification. Compare the old application, user files and registered version before retrying. This recovery mechanism is limited to handled failures and application files.
