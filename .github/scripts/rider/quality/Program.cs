using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

var files=JsonSerializer.Deserialize<Dictionary<string,int>>(File.ReadAllText(args[0]))!;
foreach(var file in files.Keys.Where(f=>f.EndsWith(".cs"))) {
    var root=CSharpSyntaxTree.ParseText(File.ReadAllText(file)).GetRoot();
    foreach(var node in root.DescendantNodes()) {
        var span=node.GetLocation().GetLineSpan();
        var start=span.StartLinePosition.Line+1;
        var end=span.EndLinePosition.Line+1;
        string? rule=null;
        string label="";
        if(node is ClassDeclarationSyntax cls && end-start+1>1000) {
            rule="CS-Class"; label=cls.Identifier.ValueText;
        } else if(node is BaseMethodDeclarationSyntax method && end-start+1>100) {
            rule="CS-Length";label=method is MethodDeclarationSyntax m ? m.Identifier.ValueText : method.Kind().ToString();
        } else if(node is CatchClauseSyntax c) {
            if(c.Block.Statements.Count==0) rule="CS-EmptyCatch";
            else if(c.Block.Statements.Count==1 && c.Block.Statements.First() is ReturnStatementSyntax or ContinueStatementSyntax or BreakStatementSyntax)
                rule="CS-CatchReturn";
        }
        if(rule!=null)Console.WriteLine(JsonSerializer.Serialize(new {file,start,end,rule,label}));
    }
}
