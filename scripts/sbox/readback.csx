// A run_csharp method body. Read the actual scene object, without reloading a model by path.
var scene = Editor.SceneEditorSession.Active.Scene;
var go = scene.GetAllObjects( true ).Single( obj => obj.Name == "Greenware proof" );
var renderer = go.Components.Get<ModelRenderer>();
var model = renderer.Model;
if ( model is null || model.IsError )
    throw new Exception( "The placed renderer has no usable model." );

var vertices = model.GetVertices();
var indices = model.GetIndices();
if ( vertices is null || indices is null || indices.Length > 12288 )
    throw new Exception( "Use a small model with readable full-detail geometry (up to 4096 triangles)." );

var draws = new List<object>();
// Each exported file contains one detail level. GetIndexCountForLod(0) can
// describe just the first mesh. Verify coverage of the entire returned buffer.
var covered = new bool[indices.Length];
for ( var i = 0; i < model.Materials.Length; i++ )
{
    cancellationToken.ThrowIfCancellationRequested();
    var start = model.GetIndexStart( i );
    var count = model.GetIndexCount( i );
    var offset = model.GetBaseVertex( i );
    if ( count <= 0 || start < 0 || count > indices.Length - start )
        throw new Exception( $"Invalid full-detail index range for material {i}." );
    for ( var j = start; j < start + count; j++ )
    {
        if ( covered[j] )
            throw new Exception( $"Repeated index range at material {i}." );
        covered[j] = true;
    }
    draws.Add( new {
        material = model.Materials[i]?.ResourcePath,
        indices = indices[start..(start + count)].Select( x => (long)x + offset ).ToArray()
    } );
}

if ( covered.Any( present => !present ) )
    throw new Exception( "Material draws did not cover the entire index buffer." );
var p = go.WorldPosition;
var a = go.WorldRotation.Angles();
var s = go.WorldScale;
return System.Text.Json.JsonSerializer.Serialize( new {
    id = go.Id,
    model = model.ResourcePath,
    material_override = renderer.MaterialOverride?.ResourcePath,
    position = new[] { p.x, p.y, p.z },
    angles = new[] { a.pitch, a.yaw, a.roll },
    scale = new[] { s.x, s.y, s.z },
    vertices = vertices.Select( v => new[] {
        v.Position.x, v.Position.y, v.Position.z, v.Normal.x, v.Normal.y, v.Normal.z,
        v.TexCoord0.x, v.TexCoord0.y
    } ).ToArray(),
    index_count = indices.Length,
    level_index_count = model.GetIndexCountForLod( 0 ),
    draws
} );
