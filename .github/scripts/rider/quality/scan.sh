#!/usr/bin/env bash
set -euo pipefail
out="$PWD/evidence"
scripts="$PWD/.github/scripts/rider/quality"
cd source
git diff -U0 --no-color "$BASE_SHA" "$HEAD_SHA" -- src/aspnet-core/src src/vue/src src/uni-app/src | grep -E '^(\+\+\+ b/|@@ )' > "$out/ranges"
python3 "$scripts/scope.py" "$out"
case "$PART" in
syntax)
 dotnet build "$scripts/Syntax.csproj" -v:q
 dotnet "$scripts/bin/Debug/net10.0/Syntax.dll" "$out/paths.json" > "$out/syntax.jsonl"
 ;;
backend)
 cd src/aspnet-core
 cat >> .editorconfig <<'EOF'

[*.cs]
dotnet_diagnostic.CA1502.severity = warning
dotnet_diagnostic.CA1031.severity = warning
dotnet_diagnostic.IDE0051.severity = warning
# The pilot reports diagnostics without applying third-party build gates.
dotnet_diagnostic.MA0037.severity = warning
dotnet_diagnostic.MA0039.severity = warning
dotnet_diagnostic.MA0049.severity = warning
dotnet_diagnostic.MA0051.severity = warning
MA0051.maximum_lines_per_method = 100
MA0051.maximum_statements_per_method = 0
EOF
 echo 'CA1502(Method): 15' > CodeMetricsConfig.txt
 cat > "$RUNNER_TEMP/pilot.targets" <<'EOF'
<Project>
 <ItemGroup>
   <AdditionalFiles Include="$(PilotRoot)/CodeMetricsConfig.txt"/>
   <PackageReference Include="Meziantou.Analyzer" Version="3.0.359" PrivateAssets="all" />
 </ItemGroup>
 <PropertyGroup>
   <ErrorLog>$(PilotOut)/$(MSBuildProjectName).sarif,version=2.1</ErrorLog>
   <EnableNETAnalyzers>true</EnableNETAnalyzers>
   <EnforceCodeStyleInBuild>true</EnforceCodeStyleInBuild>
 </PropertyGroup>
</Project>
EOF
 for app in Web.Host FengShenSyncJob Migrator;do
   dotnet build "src/YoyoBoot.Template.$app/YoyoBoot.Template.$app.csproj" -v:q -p:CustomAfterMicrosoftCommonTargets="$RUNNER_TEMP/pilot.targets" -p:PilotRoot="$PWD" -p:PilotOut="$out" -p:TreatWarningsAsErrors=false > "$RUNNER_TEMP/build.log" 2>&1 || { tail -30 "$RUNNER_TEMP/build.log";exit 1; }
 done
 ls "$out"/*.sarif
 ;;
frontend)
 npm install -g pnpm@12.16.1
 cd src/vue
 pnpm install --frozen-lockfile
 npm install --ignore-scripts --prefix "$scripts" eslint-plugin-sonarjs@4.2.3 eslint@9.15.0
 node --max-old-space-size=6000 "$scripts/lint.mjs" "$out"
 ;;
clones)
 npm install --prefix "$scripts" jscpd@5.4.4
 "$scripts/node_modules/.bin/jscpd" --min-lines 10 --min-tokens 70 --reporters json --output "$out" "$RUNNER_TEMP/scope"
 test -s "$out/jscpd-report.json"
 git checkout -q --detach "$BASE_SHA"
 mkdir "$RUNNER_TEMP/base" "$out/base"
 RUNNER_TEMP="$RUNNER_TEMP/base" python3 "$scripts/scope.py" "$out/base"
 "$scripts/node_modules/.bin/jscpd" --min-lines 10 --min-tokens 70 --reporters json --output "$out/base" "$RUNNER_TEMP/base/scope"
 mv "$out/base/jscpd-report.json" "$out/baseline.json"
 test -s "$out/baseline.json"
 ;;
esac
