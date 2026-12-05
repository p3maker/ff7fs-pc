## Summary
What this pull request changes and why.

## Type of change
- [ ] Bug fix
- [ ] New feature / preservation improvement
- [ ] Lua patch (`patches/lua/*.patch`)
- [ ] Server / protocol (`server/`)
- [ ] Build / launcher (`bootstrap/`, `launcher/`)
- [ ] Documentation

## Checklist
- [ ] No game files, assets, original Lua scripts, binaries or keys are included.
- [ ] `tools/verify_clean_repo.py --strict` passes.
- [ ] Modified Python files compile (`python -m py_compile`).
- [ ] Modified `.ps1` scripts are 7-bit ASCII.
- [ ] Lua patches keep CRLF line endings and pass `tools/dev_lua.py verify`.
