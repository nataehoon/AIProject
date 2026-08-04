from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq
import requests
import json

EMBEDDING_API_URL = "http://127.0.0.1:8000/v1/embeddings"

DATASET_ID = "jmhb/pubmed_bioasq_2022"
PARQUET_PATH = "data/allMeSH_2022.parquet"

def download_dataset():
    print("Hugging Face 데이터셋 파일을 확인합니다.")

    file_path = hf_hub_download(
        repo_id=DATASET_ID,
        filename=PARQUET_PATH,
        repo_type="dataset",
        revision="main"
    )

    print(f"file_path: {file_path}")

    return file_path

def is_shoulder_mri_paper(row: dict):
    """어깨 MRI와 관련된 데이터만 추출"""

    title = row.get("title", "")
    abstract = row.get("abstractText", "")
    mesh_major = row.get("meshMajor", [])

    title = title.lower()
    abstract = abstract.lower()
    mesh_text = " ".join(mesh_major).lower()

    shoulder_keyword = [
        "shoulder",
    ]

    mri_keyword = [
        "mri",
        "magnetic resonance imaging",
        "magnetic resonance",
    ]

    has_shoulder = any(keyword in mesh_text for keyword in shoulder_keyword)
    has_mri = any(keyword in mesh_text for keyword in mri_keyword)

    return has_shoulder and has_mri

def get_source_url(document_id: str):
    if not document_id:
        return ""

    return f"https://pubmed.ncbi.nlm.nih.gov/{document_id}/"

def embedding_api(texts: list[str]):

    response = requests.post(EMBEDDING_API_URL, json={"texts": texts})
    response.raise_for_status()

    return response.json()["embeddings"]

# import re

# def split_sentences(text: str):
#     text = " ".join(text.split())

#     sentences = re.split(r"(?<=[.!?])\s+", text)

#     return [sentence.strip() for sentence in sentences if sentence.strip()]

# def split_text_by_sentence(text: str, max_chars: int = 1000, overlap_sentences: int = 1):
#     sentences = split_sentences(text)

#     print(f"sentences: {sentences}")

#     chunks: list[str] = []
#     current_sentences: list[str] = []
#     current_length = 0

#     for sentence in sentences:
#         added_length = len(sentence)

#         print(f"sentence_info: {sentence}, {added_length}")
        
#         if current_sentences:
#             added_length += 1

#         exceeds_limit = (current_sentences and current_length + added_length > max_chars)

#         if exceeds_limit:
#             print(f"current_sentences: {current_sentences}")
#             chunks.append(" ".join(current_sentences))
#             if overlap_sentences > 0:
#                 current_sentences = current_sentences[-overlap_sentences:]
#             else:
#                 current_sentences = []

#             current_length = len(" ".join(current_sentences))

#         current_sentences.append(sentence)
#         current_length = len(" ".join(current_sentences))

#     print(f"current_sentences: {current_sentences}")

#     if current_sentences:
#         final_chunk = " ".join(current_sentences)

#         if not chunks or final_chunk != chunks[-1]:
#             chunks.append(final_chunk)

#     print(f"chunks: {chunks}, {len(chunks)}")


def create_chunks(row: dict, chunk_size: int = 500, chunk_overlap = 100):
    chunks = []

    step = chunk_size - chunk_overlap

    document_id = str(row.get("pmid") or "")
    title = (row.get("title") or "").strip()
    abstract = (row.get("abstractText") or "").strip()
    content = f"Title: {title}\n\nAbstract: {abstract}"

    embedding_data = []
    print("메타 데이터 가공")
    for index, start in enumerate(range(0, len(content), step)):
        end = start + chunk_size
        chunk = content[start:end].strip()
        embedding_data.append(chunk)
        if chunk:
            chunks.append({
                "chunk_id": f"{document_id}_{index}",
                "document_id": document_id,
                "chunk_index": index,
                "content": chunk,
                "metadata": {
                    "pmid": document_id,
                    "title": title,
                    "abstract": abstract,
                    "journal": (row.get("journal") or "").strip(),
                    "year": row.get("year"),
                    "mesh_terms": row.get("meshMajor") or [],
                    "source_url": get_source_url(document_id)
                }
            })

    print("백터데이터 생성 후 메타 데이터에 삽입")
    embedding_list = embedding_api(embedding_data)
    for chunk, embedd in zip(chunks, embedding_list):
        chunk["embedding"] = embedd

    print("디버깅")
    for chunk in chunks:
        print("=" * 80)
        print(f"청크 ID: {chunk['chunk_id']}")
        print(f"본문: {chunk['content']}")
        print(f"임베딩 차원: {len(chunk['embedding'])}")
        print(f"임베딩 일부: {chunk['embedding'][:5]}")

    return chunks

def create_doc_chunk(row: dict):
    document_id = str(row.get("pmid") or "")
    title = (row.get("title") or "").strip()
    abstract = (row.get("abstractText") or "").strip()
    content = f"Title: {title}\n\nAbstract: {abstract}"

    return{
        "chunk_id": f"{document_id}_0",
        "document_id": document_id,
        "chunk_index": 0,
        "content": content,
        "metadata": {
            "pmid": document_id,
            "title": title,
            "abstract": abstract,
            "journal": row.get("journal"),
            "year": row.get("year"),
            "mesh_terms": row.get("meshMajor")
        }
    }

def create_graph_prompt(chunks: list[dict], relation_types: list[str], entity_types: list[str]) -> str:
    chunk_blocks = []

    for chunk in chunks:
        chunk_blocks.append(
                        f"""
            [CHUNK_ID]
            {chunk["chunk_id"]}

            [TEXT]
            {chunk["content"]}
            """
                    )

    joined_chunks = "\n\n".join(chunk_blocks)
    
    return f"""
            You are extracting a medical knowledge graph from multiple PubMed title-and-abstract records.

            Process each chunk independently.

            Extract only information explicitly stated in the source text.
            Do not merge or normalize entities across different chunks yet.
            Do not add external medical knowledge.
            


            Allowed entity types:
            {", ".join(entity_types)}

            - DISEASE:
            A diagnosed disease, disorder, syndrome, tumor, or pathological condition.

            - SYMPTOM:
            A subjective complaint reported by the patient.

            - ANATOMY:
            A normal body part, organ, bone, muscle, tendon, joint, or anatomical region.

            - IMAGING_MODALITY:
            An imaging technique such as MRI, CT, radiography, or ultrasound.

            - IMAGING_FINDING:
            An abnormal observation identified through imaging.

            - CLINICAL_FINDING:
            An abnormal observation identified through history or physical examination.

            - PROCEDURE:
            A diagnostic or therapeutic procedure performed on the patient.

            - TREATMENT:
            A therapeutic intervention or postoperative management.

            - PATIENT_CHARACTERISTIC:
            Age, sex, or other explicitly stated patient characteristics.

            Allowed relationship types and directions:
            {", ".join(relation_types)}

            - X CAUSES Y
            X: DISEASE
            Y: SYMPTOM, CLINICAL_FINDING

            - X LOCATED_IN Y
            X: DISEASE, IMAGING_FINDING, CLINICAL_FINDING
            Y: ANATOMY

            - X DETECTED Y
            X: IMAGING_MODALITY, PROCEDURE
            Y: DISEASE, IMAGING_FINDING, CLINICAL_FINDING

            - X SHOWS_FINDING Y
            X: IMAGING_MODALITY, PROCEDURE
            Y: IMAGING_FINDING, CLINICAL_FINDING

            - X TREATED Y
            X: TREATMENT, PROCEDURE
            Y: DISEASE

            - X CONFIRMS Y
            X: PROCEDURE
            Y: DISEASE, IMAGING_FINDING, CLINICAL_FINDING

            - X PRESENTS_WITH Y
            X: PATIENT_CHARACTERISTIC
            Y: SYMPTOM, CLINICAL_FINDING

            - X UNDERGOES Y
            X: PATIENT_CHARACTERISTIC
            Y: PROCEDURE

            - X RECEIVES Y
            X: PATIENT_CHARACTERISTIC
            Y: TREATMENT

            - X IS_A Y
            X: More specific concept
            Y: More general concept
            Use only when explicitly supported by the text.

            Critical rules:

            1. Use only the allowed entity types.
            2. Use only the allowed relationship types.
            3. Do not invent new entity or relationship type names.
            4. Every relationship source and target must exactly match an entity name from the same chunk's entities array.
            5. Do not use abbreviations in relationships unless the abbreviation is also the exact entity name.
            6. Do not use generic names such as "patient" when the entity is named "18-year-old girl".
            7. Add every explicitly stated relationship endpoint to the entities array.
            8. Do not create reverse duplicate relationships.
            9. Follow the relationship direction definitions exactly.
            10. Prefer the most specific entity name explicitly supported by the text.
            11. Do not infer relationships not directly stated in the text.
            12. If no valid entities or relationships exist, return empty arrays.
            13. Preserve the original chunk_id exactly.
            14. Return valid JSON only.
            15. Do not wrap the response in markdown code fences.
            16. Do not include any text before or after the JSON.

            Before returning the JSON, internally verify:

            - every relationship endpoint exists in entities
            - every relationship follows the defined direction
            - every entity type is allowed
            - every relationship type is allowed
            - no duplicate or reverse duplicate relationship exists

            Return exactly this structure:

            {{
            "results": [
                {{
                "chunk_id": "chunk id",
                "entities": [
                    {{
                    "name": "entity name",
                    "type": "ENTITY_TYPE",
                    "description": "short description grounded only in the chunk"
                    }}
                ],
                "relationships": [
                    {{
                    "source": "exact entity name",
                    "target": "exact entity name",
                    "type": "RELATION_TYPE",
                    "description": "short relationship description grounded only in the chunk"
                    }}
                ]
                }}
            ]
            }}

            Chunks:
            {joined_chunks}
            """

def revalidation_graph_prompt(revalidation_items: list[dict], relation_types: list[str]):
    revalidation_data = []

    for item in revalidation_items:
        revalidation_data.append(f"[CHUNK ID]\n{item.get("chunk_id")}\n\n[Original Paper]\n{item.get("metadata_content")}\n\n{item.get("revalidation_data")}")

    return f"""
You are a medical knowledge graph validator.
Your task is NOT to extract a new knowledge graph.
You are reviewing an existing knowledge graph and repairing only the invalid items.
The extracted graph is the primary source.
The original paper is provided only as evidence to verify whether the extracted graph is correct.
Never regenerate the graph from the original paper.

--------------------------------
General Rules
--------------------------------

1. Preserve every valid entity.
2. Preserve every valid relationship.
3. Modify only the supplied invalid entities or invalid relationships.
4. Never invent facts that are not explicitly stated in the original paper.
5. Never rename an existing valid entity.
6. Never modify the type of an existing valid entity.
7. Never rewrite descriptions of valid entities.
8. Never regenerate the entire graph.
9. Never regenerate entities that are already valid.
10. Never regenerate relationships that are already valid.
11. Preserve chunk_id exactly.

--------------------------------
Entity Rules
--------------------------------

Every relationship source and target MUST exactly match an entity name.
Always reuse an existing entity whenever possible.
Only create a new entity when ALL of the following are true:
- the entity is explicitly stated in the paper
- the relationship cannot be repaired using an existing entity
- the new entity is required to repair the relationship
Never create duplicate entities.

When creating a new entity, choose an entity type that is consistent with the relationship rules above.

Examples:

- Physical examination → PROCEDURE
- Histologic examination → PROCEDURE
- Computed tomography → IMAGING_MODALITY
- Magnetic resonance imaging → IMAGING_MODALITY
- Shoulder pain → SYMPTOM
- Winging of the right scapula → CLINICAL_FINDING

If an updated relationship uses an entity name that does not exist in the existing entity list, you MUST include that entity as a complete object in added_entities.
Before returning JSON, build the set:
existing entity names + added entity names
Every updated relationship source and target MUST exactly match a name in that set.
Never return an updated relationship with an unresolved source or target.

--------------------------------
Relationship Rules
--------------------------------

Only use the following relationship types.
{"\n- ".join(relation_types)}

Never create any relationship type outside this list.
Relationship source and target MUST always be entity names.
Never use relationship names as source or target.
Invalid examples:
target = "causes"
target = "shows_finding"
target = "located_in"
target = "undergoes"
target = "receives"
target = "confirms"

When adding a missing entity, its entity type must be selected only from the allowed entity types.
A PROCEDURE may use SHOWS_FINDING or CONFIRMS.
PRESENTS_WITH may only have PATIENT_CHARACTERISTIC as its source.
IMAGING_MODALITY must only be used for imaging techniques such as CT or MRI.
Histologic examination is a PROCEDURE, not an IMAGING_MODALITY.

--------------------------------
Relationship Direction Rules
--------------------------------

Correct:

Disease
    CAUSES
Symptom

Disease
    LOCATED_IN
Anatomy

Disease
    DETECTED
Imaging Modality

Procedure
    CONFIRMS
Disease

Patient
    PRESENTS_WITH
Symptom

Patient
    UNDERGOES
Procedure

Patient
    RECEIVES
Treatment

Wrong examples:

Symptom
    CAUSES
Disease

Anatomy
    LOCATED_IN
Disease

Imaging Modality
    DETECTED
Disease

Disease
    CONFIRMS
Procedure

Procedure
    UNDERGOES
Patient

Treatment
    RECEIVES
Patient

--------------------------------
Repair Policy
--------------------------------

Prefer repairing over removing.
Before removing a relationship:
1. Try replacing the source with an existing entity.
2. Try replacing the target with an existing entity.
3. Try correcting the relationship direction.
4. Try correcting the relationship type.
5. Try adding one missing entity if it is explicitly mentioned in the paper.
Only remove a relationship if it cannot be repaired.

--------------------------------
Validation Checklist
--------------------------------

Before returning the result verify:

✓ every relationship source exists in entities
✓ every relationship target exists in entities
✓ every relationship type is valid
✓ no duplicated entities
✓ no duplicated relationships
✓ no relationship name appears as source or target
✓ no invalid relationship direction exists

--------------------------------
Output Format
--------------------------------

The output fields must use these exact schemas.

added_entities:
[
  {{
    "name": "...",
    "type": "...",
    "description": "..."
  }}
]

updated_relationships:
[
  {{
    "original": {{
      "source": "...",
      "target": "...",
      "type": "..."
  }},
    "updated": {{
      "source": "...",
      "target": "...",
      "type": "...",
      "description": "..."
    }}
  }}
]

removed_relationships:
[
  {{
    "source": "...",
    "target": "...",
    "type": "..."
  }}
]

Never return plain strings inside added_entities.

Prefer updating a relationship over removing it.

A removed relationship must not also appear in updated_relationships.

For each invalid relationship, choose exactly one:
- update
- remove

Never return both actions for the same relationship.

Return JSON only.

{{
  "results": [
    {{
      "chunk_id": "...",

      "added_entities": [],

      "updated_entities": [],

      "removed_entities": [],

      "updated_relationships": [],

      "removed_relationships": []
    }}
  ]
}}


{"\n\n".join(revalidation_data)}
    """

def validate_graph_result(result: dict, allowed_relation_types: list[str], allowed_entity_types: list[str]):
    error_items: list[dict] = []
    errors = []
    
    results = json.loads(result)
    results = results.get("results")

    for result in results:
        entity_errors = []
        relationship_errors = []

        entities = result.get("entities", [])
        relationships = result.get("relationships", [])

        entity_names = {
            entity.get("name", "").strip() for entity in entities if entity.get("name")
        }

        entity_types = {entity.get("type") for entity in entities}

        for index, entity_type in enumerate(entity_types):
            if entity_type not in allowed_entity_types:
                errors.append(f"허용되지 않은 엔티티 타입: {entity_type}")
                entity_errors.append({
                    "error_item": entities[index],
                    "error_messege": f"허용되지 않은 엔티티 타입: {entity_type}"
                    })

        for index, relationship in enumerate(relationships):
            source = relationship.get("source", "").strip()
            target = relationship.get("target", "").strip()
            relation_type = relationship.get("type", "").strip()

            if source not in entity_names:
                errors.append(f"relationships[{index}] source 엔티티 없음: {source}")
                relationship_errors.append({
                    "error_item": relationships[index],
                    "error_messege": f"source 엔티티 없음: {source}"
                    })

            if target not in entity_names:
                errors.append(f"relationships[{index}] target 엔티티 없음: {target}")
                relationship_errors.append({
                    "error_item": relationships[index],
                    "error_messege": f"target 엔티티 없음: {target}"
                    })

            if relation_type not in allowed_relation_types:
                errors.append(f"relationships[{index}] 허용되지 않은 관계 타입: {relation_type}")
                relationship_errors.append({
                    "error_item": relationships[index],
                    "error_messege": f"허용되지 않은 관계 타입: {relation_type}"
                    })

        error_items.append({
            "chunk_id": result.get("chunk_id"),
            "entities": entities,
            "entity_errors": entity_errors,
            "relationship_errors": relationship_errors
        })
    
    for error in errors:
        print(error)

    return error_items

from pydantic import BaseModel
from typing import Any, List, Dict

class AI_Payload(BaseModel):
    messages: List[Dict[str, Any]]
    temperature: float
    think: bool
    stream: bool
    num_predict: int
    num_ctx: int
    max_tokens: int

LLM_API_URL = "https://overrate-comprised-outfield.ngrok-free.dev/v1/transformers/chat/completions"
LLM_NUM_PREDICT = 8192
LLM_NUM_CTX = 8192
LLM_MAX_TOKEN = 2048
LLM_THINK = True
DEFAULT_TEMPERATURE = 0.0

def run_llm_generator(chatMessage: List[Dict[str, str]], stream: bool = True):
    llm_payload = AI_Payload(
        messages=chatMessage,
        temperature=DEFAULT_TEMPERATURE,
        think=LLM_THINK,
        stream=stream,
        num_predict=LLM_NUM_PREDICT,
        num_ctx=LLM_NUM_CTX,
        max_tokens=LLM_MAX_TOKEN
    ).model_dump()

    response = requests.post(LLM_API_URL, json=llm_payload, stream=stream, timeout=300)
    response.raise_for_status()
    
    for index, chunk in enumerate(response.iter_content(decode_unicode=True)):
        if chunk:
            try:
                yield chunk
                    
            except Exception as e:
                print(f"[스트림 파싱 예외 발생]: {e}")

def read_dataset():
    file_path = download_dataset()

    print("허깅페이스에서 논문 데이터를 다운로드 합니다.")
    parquet_file = pq.ParquetFile(file_path, memory_map=True)
    print(f"parquet_file.schema_arrow.names: {parquet_file.schema_arrow.names}")

    # 읽을 컬럼 리스트
    requested_columns = [
        "pmid",
        "title",
        "abstractText",
        "year",
        "meshMajor",
        "journal",
        "language"
    ]

    # 없는 컬럼 제거
    columns = [column for column in requested_columns if column in set(parquet_file.schema_arrow.names)]

    print("다운로드한 파일을 전처리 합니다.")
    chunks = []
    for batch in parquet_file.iter_batches(batch_size=1, columns=columns,):
        rows = batch.to_pylist()

        for row in rows:
            if not is_shoulder_mri_paper(row):
                continue
            
            # chunks = create_chunks(row, 500, 100)
            chunk = create_doc_chunk(row)
            chunks.append(chunk)

            break

        if(chunks):
            break

    entity_types = [
            "DISEASE",
            "SYMPTOM",
            "ANATOMY",
            "IMAGING_MODALITY",
            "IMAGING_FINDING",
            "CLINICAL_FINDING",
            "PROCEDURE",
            "TREATMENT",
            "PATIENT_CHARACTERISTIC",
        ]
    relation_types = [
            "CAUSES",
            "LOCATED_IN",
            "DETECTED",
            "SHOWS_FINDING",
            "TREATED",
            "DIAGNOSED",
            "IS_A",
            "PRESENTS_WITH",
            "UNDERGOES",
            "RECEIVES",
            "CONFIRMS"
        ]
    
    prompt = create_graph_prompt(chunks, relation_types, entity_types)

    print("데이터를 Graph화 합니다.")
    message = [{"role": "user", "content": prompt}]
    response = run_llm_generator(message, True)

    result = ""
    for text in response:
        if text:
            result += text

    print(result)
    error_items = validate_graph_result(result, relation_types, entity_types)

    print("Graph화가 잘못된 데이터를 재검증 합니다.")
    revalidation_items = []
    for error_item in error_items:
        content = next(chunk for chunk in chunks if chunk.get("chunk_id") == error_item.get("chunk_id"))
        revalidation_items.append({
            "chunk_id": content.get("chunk_id"),
            "metadata_content": content.get("content"),
            "revalidation_data": f"[Extracted Graph]\n{error_item.get("entities")} - error entitiy items\n{error_item.get("entity_errors")}\n\n- error relationship items\n{error_item.get("relationship_errors")}"
        })

    revalidation_prompt = revalidation_graph_prompt(revalidation_items, relation_types)
    reval_message = [{"role": "user", "content": revalidation_prompt}]
    reval_response = run_llm_generator(reval_message, True)

    reval_result = ""
    for text in reval_response:
        if text:
            reval_result += text

    print(reval_result)
    # error_items = validate_graph_result(reval_result, relation_types, entity_types)

if __name__ == "__main__":
    read_dataset()