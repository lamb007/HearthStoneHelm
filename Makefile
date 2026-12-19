# HearthStoneHelm (炉石星舵) Build & Release Makefile
# Separates Local macOS (persistent Apple Development signing so TCC permissions survive rebuilds),
# Remote / CI macOS Release (dedicated release identity + optional CI keychain),
# and Windows packaging (NSIS + Portable).

APP_NAME := HearthStoneHelm
BUNDLE_ID := com.hearthstonehelm.desktop
INSTALL_DIR := /Applications/$(APP_NAME).app
DESKTOP_DIR := desktop
FRONTEND_DIR := frontend
RELEASE_MAC_DIR := $(DESKTOP_DIR)/release/mac-arm64
MAC_APP_BUNDLE := $(RELEASE_MAC_DIR)/$(APP_NAME).app
DIST_DIR := dist
DIST_MAC_DIR := $(DIST_DIR)/mac
DIST_WIN_DIR := $(DIST_DIR)/win
LSREGISTER := /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

# --- Signing Configuration (mirrors voice-input-method-mac convention) ---
# Local builds auto-detect your machine's "Apple Development" certificate so macOS
# Accessibility & Screen Recording permissions stay valid across rebuilds.
DETECTED_DEVELOPMENT_CODE_SIGN_IDENTITY := $(shell security find-identity -v -p codesigning 2>/dev/null | awk -F\" '/Apple Development/ { print $$2; exit }')
DEVELOPMENT_CODE_SIGN_IDENTITY ?= $(if $(DETECTED_DEVELOPMENT_CODE_SIGN_IDENTITY),$(DETECTED_DEVELOPMENT_CODE_SIGN_IDENTITY),-)

# Remote / CI release builds require an explicit release signing identity
# (e.g. "Developer ID Application: ..." or "HearthStoneHelm Release Signing"),
# unless ALLOW_ADHOC_RELEASE=1 is passed explicitly.
RELEASE_CODE_SIGN_IDENTITY ?= HearthStoneHelm Release Signing
RELEASE_KEYCHAIN_PATH ?=
ALLOW_ADHOC_RELEASE ?= 0
CODE_SIGN_IDENTITY ?= $(DEVELOPMENT_CODE_SIGN_IDENTITY)

LOCAL_ENV_FILE ?= .env.local
ifneq ($(wildcard $(LOCAL_ENV_FILE)),)
include $(LOCAL_ENV_FILE)
endif

.PHONY: help test test-py test-fe web signing-info \
	build-mac-local install-mac run-mac dmg-mac-local reset-mac-tcc \
	require-release-signing-identity release-mac ci-mac \
	pack-win-local build-win-local run-win verify-win-manifest release-win ci-win \
	clean

WIN_LOCAL_UNSIGNED ?= 0

help:
	@echo "HearthStoneHelm (炉石星舵) Makefile Targets"
	@echo ""
	@echo "  开发与测试:"
	@echo "    make test               运行全部 Python 单测 + 浮窗单测 + 前端构建检查"
	@echo "    make test-py            运行全部 Python 回归测试 (pytest)"
	@echo "    make test-fe            运行前端浮窗逻辑单测 (matchOverlay.test.mjs)"
	@echo "    make web                构建前端并同步到 desktop/web-dist"
	@echo "    make signing-info       查看本机检测到的签名证书与已安装 App 签名信息"
	@echo ""
	@echo "  本地 macOS（固定 Apple Development 签名，重打包不掉辅助功能/录屏权限）:"
	@echo "    make build-mac-local    快速打包本地签名版 .app（跳过 DMG 压缩）"
	@echo "    make install-mac        本地签名打包 + ditto 安装到 /Applications/HearthStoneHelm.app"
	@echo "    make run-mac            install-mac 并启动炉石星舵"
	@echo "    make dmg-mac-local      本地签名打包 .dmg + .zip（含 sha256）"
	@echo "    make reset-mac-tcc      重置本机 HearthStoneHelm 的辅助功能/录屏权限（测新手引导用）"
	@echo ""
	@echo "  远端 / CI 流水线 macOS（与本地签名隔离）:"
	@echo "    make release-mac        使用 RELEASE_CODE_SIGN_IDENTITY 打包发布版 macOS DMG/ZIP + sha256"
	@echo "    make ci-mac             CI 流水线入口：先跑测试再打包发布版 macOS（支持 RELEASE_KEYCHAIN_PATH）"
	@echo ""
	@echo "  Windows 端（本地或 CI Windows Runner）:"
	@echo "    make pack-win-local     快速打包本地未签名 Windows 解压版（win-unpacked）并核验 UAC 清单"
	@echo "    make build-win-local    打包本地 Windows NSIS 安装包 + Portable 便携版（免符号链接权限）"
	@echo "    make run-win            打包本地 win-unpacked 并以管理员权限启动 HearthStoneHelm.exe"
	@echo "    make verify-win-manifest 校验 Windows EXE 是否已内嵌 requireAdministrator 提权清单"
	@echo "    make release-win        打包 Windows 发布产物并汇总到 dist/win/（含 SHA256SUMS.txt）"
	@echo "    make ci-win             CI 流水线入口：跑全部单测并打包 Windows 发布产物"
	@echo ""
	@echo "  清理:"
	@echo "    make clean              清理 frontend/dist、desktop/web-dist、desktop/release、dist"

# ----------------------------------------------------------------------
# Testing & Web Build
# ----------------------------------------------------------------------
test-py:
	@echo "🧪 Running Python unit tests..."
	uv run --no-sync pytest -q

test-fe:
	@echo "🧪 Running Frontend overlay tests..."
	node --experimental-strip-types --test $(FRONTEND_DIR)/tests/matchOverlay.test.mjs $(FRONTEND_DIR)/tests/wildEvaluation.test.mjs

web:
	@echo "🎨 Building React WebUI & syncing to $(DESKTOP_DIR)/web-dist..."
	pnpm --dir $(DESKTOP_DIR) run build:web

test: test-py test-fe web
	@echo "✅ All checks passed."

signing-info:
	@echo "Detected local Apple Development identity : $(DEVELOPMENT_CODE_SIGN_IDENTITY)"
	@echo "Active CODE_SIGN_IDENTITY                 : $(CODE_SIGN_IDENTITY)"
	@echo "Configured RELEASE_CODE_SIGN_IDENTITY     : $(RELEASE_CODE_SIGN_IDENTITY)"
	@echo "Configured RELEASE_KEYCHAIN_PATH          : $(if $(RELEASE_KEYCHAIN_PATH),$(RELEASE_KEYCHAIN_PATH),(default login keychain))"
	@echo ""
	@if [ -d "$(INSTALL_DIR)" ]; then \
		echo "Installed app signature ($(INSTALL_DIR)):"; \
		codesign -dv --verbose=2 "$(INSTALL_DIR)" 2>&1 | grep -E "Authority=|Identifier=|TeamIdentifier=|Signature=|CDHash=|Designated" || true; \
		codesign -d -r- "$(INSTALL_DIR)" 2>&1 || true; \
	else \
		echo "Installed app not found at $(INSTALL_DIR)"; \
	fi

# ----------------------------------------------------------------------
# Local macOS Packaging (Persistent Apple Development Cert)
# ----------------------------------------------------------------------
build-mac-local:
	@echo "🔏 [Local macOS] Signing with: $(DEVELOPMENT_CODE_SIGN_IDENTITY)"
	@CODE_SIGN_IDENTITY="$(DEVELOPMENT_CODE_SIGN_IDENTITY)" \
		pnpm --dir $(DESKTOP_DIR) run pack:mac
	@codesign --verify --deep --strict "$(MAC_APP_BUNDLE)"
	@echo "✅ Local macOS app ready: $(MAC_APP_BUNDLE)"

install-mac: build-mac-local
	@echo "📥 Installing $(APP_NAME).app to $(INSTALL_DIR)..."
	@osascript -e 'quit app "$(APP_NAME)"' 2>/dev/null || true
	@pkill -x "$(APP_NAME)" 2>/dev/null || true
	@sleep 0.5
	@rm -rf "$(INSTALL_DIR)"
	@ditto "$(MAC_APP_BUNDLE)" "$(INSTALL_DIR)"
	@codesign --verify --deep --strict "$(INSTALL_DIR)"
	@"$(LSREGISTER)" -f "$(INSTALL_DIR)" >/dev/null 2>&1 || true
	@echo "✅ Installed & verified: $(INSTALL_DIR)"

run-mac: install-mac
	@echo "🚀 Launching $(INSTALL_DIR)..."
	@open -a "$(INSTALL_DIR)"

dmg-mac-local:
	@echo "💿 [Local macOS DMG] Signing with: $(DEVELOPMENT_CODE_SIGN_IDENTITY)"
	@CODE_SIGN_IDENTITY="$(DEVELOPMENT_CODE_SIGN_IDENTITY)" \
		pnpm --dir $(DESKTOP_DIR) run dist:mac
	@mkdir -p "$(DIST_MAC_DIR)"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-*-arm64.dmg "$(DIST_MAC_DIR)/"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-*-arm64-mac.zip "$(DIST_MAC_DIR)/"
	@cd "$(DIST_MAC_DIR)" && shasum -a 256 $(APP_NAME)-*-arm64.dmg $(APP_NAME)-*-arm64-mac.zip > SHA256SUMS.txt
	@echo "✅ Local macOS DMG/ZIP ready in $(DIST_MAC_DIR)/"

reset-mac-tcc:
	@echo "🧹 Resetting macOS TCC permissions for $(BUNDLE_ID)..."
	@tccutil reset Accessibility "$(BUNDLE_ID)" || true
	@tccutil reset ScreenCapture "$(BUNDLE_ID)" || true
	@tccutil reset AppleEvents "$(BUNDLE_ID)" || true
	@echo "✅ TCC permissions reset."

# ----------------------------------------------------------------------
# Remote / CI macOS Release Packaging (Isolated Release Identity)
# ----------------------------------------------------------------------
require-release-signing-identity:
	@if [ "$(ALLOW_ADHOC_RELEASE)" = "1" ]; then \
		echo "⚠️  ALLOW_ADHOC_RELEASE=1 enabled: allowing ad-hoc signing for CI preview build."; \
	else \
		test -n "$(RELEASE_CODE_SIGN_IDENTITY)" || (echo "❌ RELEASE_CODE_SIGN_IDENTITY is required for release packaging" && exit 2); \
		test "$(RELEASE_CODE_SIGN_IDENTITY)" != "-" || (echo "❌ Ad-hoc signing (-) is forbidden for release packaging (set ALLOW_ADHOC_RELEASE=1 to override)" && exit 2); \
		if [ -n "$(RELEASE_KEYCHAIN_PATH)" ]; then \
			test -f "$(RELEASE_KEYCHAIN_PATH)" || (echo "❌ Release keychain not found: $(RELEASE_KEYCHAIN_PATH)" && exit 2); \
			security find-identity -v -p codesigning "$(RELEASE_KEYCHAIN_PATH)" 2>/dev/null | grep -F -- "$(RELEASE_CODE_SIGN_IDENTITY)" >/dev/null || (echo "❌ Release identity not found in $(RELEASE_KEYCHAIN_PATH): $(RELEASE_CODE_SIGN_IDENTITY)" && exit 2); \
		else \
			security find-identity -v -p codesigning 2>/dev/null | grep -F -- "$(RELEASE_CODE_SIGN_IDENTITY)" >/dev/null || (echo "❌ Release identity not found in keychain: $(RELEASE_CODE_SIGN_IDENTITY)" && exit 2); \
		fi; \
	fi

release-mac: require-release-signing-identity
	@echo "📦 [Release macOS] Building DMG + ZIP with identity: $(if $(filter 1,$(ALLOW_ADHOC_RELEASE)),-,$(RELEASE_CODE_SIGN_IDENTITY))"
	@CODE_SIGN_IDENTITY="$(if $(filter 1,$(ALLOW_ADHOC_RELEASE)),-,$(RELEASE_CODE_SIGN_IDENTITY))" \
		RELEASE_KEYCHAIN_PATH="$(RELEASE_KEYCHAIN_PATH)" \
		pnpm --dir $(DESKTOP_DIR) run dist:mac
	@codesign --verify --deep --strict "$(MAC_APP_BUNDLE)"
	@mkdir -p "$(DIST_MAC_DIR)"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-*-arm64.dmg "$(DIST_MAC_DIR)/"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-*-arm64-mac.zip "$(DIST_MAC_DIR)/"
	@cd "$(DIST_MAC_DIR)" && shasum -a 256 $(APP_NAME)-*-arm64.dmg $(APP_NAME)-*-arm64-mac.zip > SHA256SUMS.txt
	@echo "✅ Release macOS artifacts ready in $(DIST_MAC_DIR)/"

ci-mac: test-py test-fe release-mac
	@echo "✅ CI macOS pipeline complete."

# ----------------------------------------------------------------------
# Windows Packaging (NSIS Installer + Portable EXE + UAC Manifest Check)
# ----------------------------------------------------------------------
pack-win-local:
	@echo "🪟 [Local Windows] Building unpacked directory (win-unpacked)..."
	pnpm --dir $(DESKTOP_DIR) run pack:win:local
	@$(MAKE) verify-win-manifest
	@echo "✅ Local Windows unpacked app ready: $(DESKTOP_DIR)/release/win-unpacked/$(APP_NAME).exe"

build-win-local:
	@echo "🪟 [Local Windows] Building NSIS installer & Portable EXE (unsigned local mode)..."
	pnpm --dir $(DESKTOP_DIR) run dist:win:local
	@$(MAKE) verify-win-manifest
	@echo "✅ Local Windows artifacts built in $(DESKTOP_DIR)/release/"

run-win: pack-win-local
	@echo "🚀 Launching $(DESKTOP_DIR)/release/win-unpacked/$(APP_NAME).exe (with UAC manifest)..."
	@powershell.exe -NoProfile -Command "Start-Process explorer.exe -ArgumentList ('\"' + (Resolve-Path '$(DESKTOP_DIR)/release/win-unpacked/$(APP_NAME).exe').Path + '\"')"

verify-win-manifest:
	@echo "🔐 Verifying embedded requireAdministrator manifest in Windows binaries..."
	@uv run --no-sync python -c "import glob, sys; files = [p for p in ['$(DESKTOP_DIR)/release/win-unpacked/$(APP_NAME).exe', *glob.glob('$(DESKTOP_DIR)/release/$(APP_NAME)-Portable-*-win-x64.exe')] if __import__('os').path.isfile(p)]; assert files, 'No Windows binaries found to verify'; missing = [p for p in files if b'requireAdministrator' not in open(p, 'rb').read()]; [print(f'  OK requireAdministrator: {p}') for p in files if p not in missing]; sys.exit(f'Missing requireAdministrator manifest in: {missing}') if missing else None"

release-win:
	@echo "📦 [Release Windows] Building NSIS installer & Portable EXE..."
	@if [ "$(WIN_LOCAL_UNSIGNED)" = "1" ]; then \
		pnpm --dir $(DESKTOP_DIR) run dist:win:local; \
	else \
		pnpm --dir $(DESKTOP_DIR) run dist:win; \
	fi
	@$(MAKE) verify-win-manifest
	@mkdir -p "$(DIST_WIN_DIR)"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-Setup-*-win-x64.exe "$(DIST_WIN_DIR)/"
	@cp -f "$(DESKTOP_DIR)"/release/$(APP_NAME)-Portable-*-win-x64.exe "$(DIST_WIN_DIR)/"
	@uv run --no-sync python -c "import glob, hashlib, os; files = sorted(glob.glob('$(DIST_WIN_DIR)/*.exe')); lines = [f'{hashlib.sha256(open(f, \"rb\").read()).hexdigest()}  {os.path.basename(f)}' for f in files]; open('$(DIST_WIN_DIR)/SHA256SUMS.txt', 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n'); print('\n'.join(lines))"
	@echo "✅ Release Windows artifacts ready in $(DIST_WIN_DIR)/"

ci-win: test-py test-fe release-win
	@echo "✅ CI Windows pipeline complete."

# ----------------------------------------------------------------------
# Cleanup
# ----------------------------------------------------------------------
clean:
	@echo "🧹 Cleaning build outputs..."
	rm -rf "$(FRONTEND_DIR)/dist" "$(DESKTOP_DIR)/web-dist" "$(DESKTOP_DIR)/release" "$(DIST_DIR)"
	@echo "✅ Clean complete."
