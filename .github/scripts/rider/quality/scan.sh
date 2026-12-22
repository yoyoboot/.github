#!/usr/bin/env bash
set -euo pipefail
out="$PWD/evidence"
scripts="$PWD/.github/scripts/rider/quality"
cd source
if [[ "$REVISION" == target && -n "$BASE_SHA" ]]; then
 git -c core.quotePath=false diff --find-renames -U0 --no-color "$BASE_SHA" "$HEAD_SHA" -- src/aspnet-core/src src/vue/src | sed -n -E '/^(\+\+\+ b\/|@@ |rename from |rename to )/p' > "$out/ranges"
fi
node -v > "$out/node"
if [[ "$PART" == backend || "$PART" == syntax ]]; then dotnet --version > "$out/sdk";fi
if [[ "$PART" == clones ]]; then python3 -m pip install --user pygments==2.19.2;fi
python3 "$scripts/scope.py" "$out"
case "$PART" in
syntax)
 dotnet build "$scripts/Syntax.csproj" -v:q
 bash src/.github/scripts/nightly/offline.sh dotnet "$scripts/bin/Debug/net10.0/Syntax.dll" "$out/paths.json" > "$out/syntax.jsonl"
 ;;
backend)
 cd src/aspnet-core
 cat >> .editorconfig <<'EOF'

[*.cs]
dotnet_diagnostic.CA1502.severity = warning
dotnet_diagnostic.CA1031.severity = warning
dotnet_diagnostic.IDE0051.severity = warning
dotnet_diagnostic.IDE0052.severity = warning
dotnet_diagnostic.IDE0060.severity = warning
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
   dotnet restore "src/YoyoBoot.Template.$app/YoyoBoot.Template.$app.csproj" -p:CustomAfterMicrosoftCommonTargets="$RUNNER_TEMP/pilot.targets" -p:PilotRoot="$PWD" -p:PilotOut="$out" -v:q
   bash ../.github/scripts/nightly/offline.sh dotnet build --no-restore "src/YoyoBoot.Template.$app/YoyoBoot.Template.$app.csproj" -v:q -p:CustomAfterMicrosoftCommonTargets="$RUNNER_TEMP/pilot.targets" -p:PilotRoot="$PWD" -p:PilotOut="$out" -p:TreatWarningsAsErrors=false > "$RUNNER_TEMP/build.log" 2>&1 || { tail -30 "$RUNNER_TEMP/build.log";exit 1; }
 done
 ls "$out"/YoyoBoot.Template.{Web.Host,FengShenSyncJob,Migrator}.sarif
 cd ../..
 ;;
frontend)
 npm install -g pnpm@12.16.1
 cd src/vue
 pnpm install --frozen-lockfile
 npm install --ignore-scripts --prefix "$scripts" eslint-plugin-sonarjs@4.2.3 eslint@9.15.0
 bash ../.github/scripts/nightly/offline.sh node --max-old-space-size=6000 "$scripts/lint.mjs" "$out"
 cd ../..
 ;;
clones)
 npm install --prefix "$scripts" jscpd@5.4.4
 bash src/.github/scripts/nightly/offline.sh "$scripts/node_modules/.bin/jscpd" --min-lines 10 --min-tokens 70 --reporters json --output "$out" "$RUNNER_TEMP/scope"
 test -s "$out/jscpd-report.json"
 python3 "$scripts/features.py" "$out" clones
 ;;
esac
if [[ "$PART" == backend || "$PART" == frontend ]]; then python3 "$scripts/features.py" "$out";fi
