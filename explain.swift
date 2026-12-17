// Optional, on-device incident annotation. No access to the simulation or its policies.
import Foundation
import FoundationModels

guard SystemLanguageModel.default.isAvailable else {
    FileHandle.standardError.write(Data("On-device model unavailable.\n".utf8))
    exit(1)
}
let evidence = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
let session = LanguageModelSession(model: SystemLanguageModel.default, instructions: """
    You are annotating a fictional workflow trace. Write two short sentences in plain English.
    Explain why checking the invoice number alone was insufficient. Then state what approval is needed next.
    The guard prevented payment. Use only the facts in the input. No headings. Keep it under 40 words.
    """)
do {
    let response = try await session.respond(to: evidence, options: GenerationOptions(sampling: .greedy))
    print(response.content)
} catch {
    FileHandle.standardError.write(Data("The model did not return an explanation.\n".utf8))
    exit(1)
}
