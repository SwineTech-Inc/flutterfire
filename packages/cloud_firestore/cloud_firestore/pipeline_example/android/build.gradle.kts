allprojects {
    repositories {
        google()
        mavenCentral()
        // SwineTech: the fork's firebase-firestore, shared with the main example. Put it there first, from
        // the repository root:
        // .github/workflows/scripts/fetch-fork-firestore.sh packages/cloud_firestore/cloud_firestore/example/android/fork-maven
        // No other repository is searched for this library.
        exclusiveContent {
            forRepository { maven { url = uri("$rootDir/../../example/android/fork-maven") } }
            filter { includeModule("com.google.firebase", "firebase-firestore") }
        }
    }
    // SwineTech: the Firebase BoM asks for the stock 27.1.0, which Gradle ranks above 27.1.0-a.
    // Keep this version the same as the one in the plugin's android/build.gradle.
    configurations.all {
        resolutionStrategy {
            force("com.google.firebase:firebase-firestore:27.1.0-a")
        }
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
