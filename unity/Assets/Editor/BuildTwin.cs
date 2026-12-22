using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

// Twin > Build Windows demo: makes Assets/Lastwaechter.unity from the Blender
// model and builds ../LocalDemo/Lastwaechter.exe. The scene and Assets/Materials
// are made again on every build, so edit Station.cs or unity/plant_fbx.py,
// not the scene.
public static class BuildTwin
{
    const string Name = "Lastwaechter", Model = "Assets/Plant/Lastwaechter.fbx", Materials = "Assets/Materials";
    const string PolyHaven = "Assets/ThirdParty/PolyHaven/";

    [MenuItem("Twin/Build scene")]
    public static void BuildScene()
    {
        if (!Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
        PlayerSettings.colorSpace = ColorSpace.Linear;
        QualitySettings.SetQualityLevel(QualitySettings.names.Length - 1, true);
        QualitySettings.shadows = ShadowQuality.All;
        QualitySettings.shadowResolution = ShadowResolution.VeryHigh;
        QualitySettings.shadowDistance = 25;
        QualitySettings.shadowCascades = 4;
        QualitySettings.antiAliasing = 4;
        var normal = (TextureImporter)AssetImporter.GetAtPath(PolyHaven + "concrete_floor_03_nor_gl_1k.jpg");
        if (normal.textureType != TextureImporterType.NormalMap) { normal.textureType = TextureImporterType.NormalMap; normal.SaveAndReimport(); }

        var look = JsonUtility.FromJson<Station.Look>(File.ReadAllText(Model.Replace(".fbx", ".materials.json")));
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var model = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(Model));
        model.name = "Plant model";
        Finish(model, look);

        var sky = new Material(Shader.Find("Skybox/Panoramic"));
        sky.SetTexture("_MainTex", AssetDatabase.LoadAssetAtPath<Texture2D>(PolyHaven + "empty_warehouse_01_1k.hdr"));
        sky.SetFloat("_Exposure", 0.8f);
        Save(sky, "Sky");
        RenderSettings.skybox = sky;
        RenderSettings.ambientMode = AmbientMode.Skybox;
        RenderSettings.ambientIntensity = 0.85f;
        RenderSettings.defaultReflectionMode = DefaultReflectionMode.Skybox;

        var cam = new GameObject("Camera") { tag = "MainCamera" }.AddComponent<Camera>();
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = new Color(0.643f, 0.659f, 0.678f);   // #A4A8AD, as in the Lichttest twin
        cam.nearClipPlane = 0.05f;
        cam.farClipPlane = 60;
        cam.allowMSAA = true;
        cam.transform.SetPositionAndRotation(new Vector3(-0.6f, 3f, 8.2f), Quaternion.LookRotation(new Vector3(0.2f, -2f, -9f)));
        // Daylight from high windows behind the viewer, a soft fill and the hall lights.
        Sun("Key", new Vector3(-3f, 6f, 5f), 1.2f, true);
        Sun("Fill", new Vector3(4f, 3f, 4f), 0.3f, false);
        foreach (float x in new[] { -4f, 0f, 4f })
        {
            var l = new GameObject("Hall light").AddComponent<Light>();
            l.type = LightType.Point;
            l.transform.position = new Vector3(x, 3.8f, -1f);
            l.range = 7;
            l.intensity = 0.6f;
            l.color = new Color(1f, 0.97f, 0.92f);
        }
        var probe = new GameObject("Reflections").AddComponent<ReflectionProbe>();
        probe.transform.position = new Vector3(0, 1.5f, -0.5f);
        probe.mode = ReflectionProbeMode.Realtime;
        probe.refreshMode = ReflectionProbeRefreshMode.OnAwake;
        probe.size = new Vector3(16, 5, 9);
        probe.resolution = 256;
        probe.boxProjection = true;

        var station = new GameObject(Name).AddComponent<Station>();
        station.look = look;
        station.model = model.transform;
        EditorSceneManager.SaveScene(scene, "Assets/" + Name + ".unity");
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene("Assets/" + Name + ".unity", true) };
        AssetDatabase.SaveAssets();
    }

    static void Sun(string name, Vector3 from, float intensity, bool shadows)
    {
        var l = new GameObject(name).AddComponent<Light>();
        l.type = LightType.Directional;
        l.transform.rotation = Quaternion.LookRotation(-from);
        l.intensity = intensity;
        l.color = new Color(1f, 0.98f, 0.95f);
        l.shadows = shadows ? LightShadows.Soft : LightShadows.None;
        l.shadowStrength = 0.9f;
        l.shadowBias = 0.02f;
        l.shadowNormalBias = 0.2f;
    }

    static void Save(Material m, string name)
    {
        Directory.CreateDirectory(Materials);
        string path = Materials + "/" + name + ".mat";
        AssetDatabase.DeleteAsset(path);
        AssetDatabase.CreateAsset(m, path);
    }

    // One shared material per Blender material, made from its surface values.
    static void Finish(GameObject model, Station.Look look)
    {
        var made = look.materials.ToDictionary(f => f.name, Make);
        foreach (var r in model.GetComponentsInChildren<Renderer>(true))
        {
            r.sharedMaterials = r.sharedMaterials.Select(m => made.TryGetValue(m.name, out var u) ? u : m).ToArray();
            r.shadowCastingMode = ShadowCastingMode.On;
            r.reflectionProbeUsage = ReflectionProbeUsage.BlendProbesAndSkybox;
        }
    }

    static Color Gamma(float[] c) => new Color(c[0], c[1], c[2]).gamma;

    static Material Make(Station.Finish f)
    {
        var m = new Material(Shader.Find("Standard")) { color = Gamma(f.color) };
        m.SetFloat("_Metallic", f.metal);
        // Clear coat has no Standard equivalent: a coated part is just glossier.
        m.SetFloat("_Glossiness", Mathf.Clamp01(1 - f.rough + 0.35f * f.coat));
        if (f.name == "concrete" || f.name == "wall_paint")
        {
            // Poly Haven concrete_floor_03; the floor and wall UVs are one tile per 2 m.
            if (f.name == "concrete")
            {
                m.mainTexture = AssetDatabase.LoadAssetAtPath<Texture2D>(PolyHaven + "concrete_floor_03_diff_1k.jpg");
                m.color = new Color(0.62f, 0.66f, 0.70f);   // the texture is warm; a grey tint gives plain hall concrete
            }
            m.SetTexture("_BumpMap", AssetDatabase.LoadAssetAtPath<Texture2D>(PolyHaven + "concrete_floor_03_nor_gl_1k.jpg"));
            m.SetFloat("_BumpScale", f.name == "concrete" ? 1f : 0.35f);
            m.EnableKeyword("_NORMALMAP");
        }
        // Lamps, LEDs and cables: emission on, its colour set at run time per renderer.
        m.EnableKeyword("_EMISSION");
        m.SetColor("_EmissionColor", Color.black);
        m.globalIlluminationFlags = MaterialGlobalIlluminationFlags.None;
        Save(m, f.name);
        return m;
    }

    [MenuItem("Twin/Build Windows demo")]
    public static void Build()
    {
        BuildScene();
        PlayerSettings.productName = Name + " Twin";   // window title
        PlayerSettings.companyName = "Aayush Motwani";
        PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
        PlayerSettings.defaultScreenWidth = 1280;
        PlayerSettings.defaultScreenHeight = 720;
        PlayerSettings.resizableWindow = true;
        var report = BuildPipeline.BuildPlayer(new[] { "Assets/" + Name + ".unity" }, "../LocalDemo/" + Name + ".exe",
            BuildTarget.StandaloneWindows64, BuildOptions.None);
        Debug.Log("Twin build " + report.summary.result);
        if (report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded) throw new System.Exception("Build failed");
    }
}
