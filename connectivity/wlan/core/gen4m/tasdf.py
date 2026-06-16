#!/usr/bin/env python3
import subprocess
import re
import sys
import os

class bcolors:
    """터미널 출력에 색상을 주기 위한 클래스"""
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

def find_and_fix_prototype(function_name: str, search_path: str) -> bool:
    """
    주어진 함수 이름으로 파일을 찾아 static 키워드를 추가합니다.
    :param function_name: 수정할 함수의 이름
    :param search_path: 검색을 시작할 경로
    :return: 수정 성공 여부
    """
    print(f"{bcolors.OKCYAN}  -> 함수 '{function_name}'가 정의된 파일을 찾습니다...{bcolors.ENDC}")
    try:
        # -r: 재귀적으로 검색, -i: 대소문자 무시, -l: 파일 이름만 출력, -w: 정확한 단어 일치
        grep_command = ["grep", "-rilw", function_name, search_path]
        result = subprocess.run(grep_command, capture_output=True, text=True, check=True)
        
        # grep 결과에서 첫 번째 파일을 대상으로 함
        file_paths = result.stdout.strip().split('\n')
        if not file_paths or not file_paths[0]:
            print(f"{bcolors.FAIL}  -> 오류: '{function_name}'을 포함하는 파일을 찾지 못했습니다.{bcolors.ENDC}")
            return False

        # .h 헤더 파일보다는 .c 소스 파일을 우선적으로 처리
        c_files = [f for f in file_paths if f.endswith('.c')]
        target_file = c_files[0] if c_files else file_paths[0]
        
        print(f"{bcolors.OKCYAN}  -> 파일을 찾았습니다: {target_file}{bcolors.ENDC}")

        with open(target_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        new_lines = []
        modified = False
        # 함수 정의 패턴: (타입) 함수명 (파라미터) {
        # 간단하지만 효과적인 휴리스틱: 라인에 함수 이름과 '('가 있고, ';'로 끝나지 않으며, 'static'이 없음
        for i, line in enumerate(lines):
            # 이미 수정되었거나, 함수 호출문일 가능성이 높은 경우는 건너뜀
            if modified or function_name not in line or '(' not in line:
                new_lines.append(line)
                continue
            
            stripped_line = line.strip()
            # 이미 static이 있거나, extern 선언, 주석, if/while 같은 제어문인 경우 제외
            if (stripped_line.startswith('static') or 
                stripped_line.startswith('extern') or
                stripped_line.startswith(('if', 'while', 'for', 'switch')) or
                stripped_line.endswith(';')):
                new_lines.append(line)
                continue

            # 함수 정의부일 가능성이 높다고 판단되면 static 추가
            print(f"{bcolors.WARNING}  -> 수정 대상 라인: {line.strip()}{bcolors.ENDC}")
            indentation = line[:len(line) - len(line.lstrip())]
            new_lines.append(f"{indentation}static {line.lstrip()}")
            modified = True
            print(f"{bcolors.OKGREEN}  -> '{function_name}' 함수에 'static' 키워드를 추가했습니다.{bcolors.ENDC}")
            # 나머지 라인들은 그대로 추가
            new_lines.extend(lines[i+1:])
            break # 한 파일에서 한번만 수정하고 루프 종료

        if not modified:
            print(f"{bcolors.FAIL}  -> 오류: '{target_file}' 파일에서 '{function_name}' 함수의 정의를 수정하지 못했습니다.{bcolors.ENDC}")
            return False

        with open(target_file, 'w', encoding='utf-8') as f:
            f.writelines(new_lines)
            
        return True

    except subprocess.CalledProcessError:
        print(f"{bcolors.FAIL}  -> 오류: grep 실행 중 '{function_name}'을(를) 찾지 못했습니다.{bcolors.ENDC}")
        return False
    except Exception as e:
        print(f"{bcolors.FAIL}  -> 파일 처리 중 예외 발생: {e}{bcolors.ENDC}")
        return False

def run_build():
    """빌드 명령을 실행하고 출력을 파싱하여 오류를 수정합니다."""
    build_command = [
        "make",
        "-f",
        "Makefile.x86",
        "MTK_COMBO_CHIP=MT6639",
        "hif=pcie"
    ]
    # 오류 패턴: error: no previous prototype for ‘<function_name>’
    prototype_error_pattern = re.compile(r"error: no previous prototype for ‘([^’]+)’")
    
    attempt = 1
    max_attempts = 100 # 무한 루프 방지

    while attempt <= max_attempts:
        print(f"\n{bcolors.BOLD}{bcolors.HEADER}===== 빌드 시도 #{attempt} ====={bcolors.ENDC}")
        print(f"{bcolors.OKBLUE}실행 명령: {' '.join(build_command)}{bcolors.ENDC}")
        
        try:
            # Popen을 사용하여 실시간으로 출력을 처리
            process = subprocess.Popen(
                build_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, # 에러를 표준 출력으로 리다이렉션
                text=True,
                encoding='utf-8',
                errors='replace'
            )

            fixed_in_this_run = False
            for line in iter(process.stdout.readline, ''):
                sys.stdout.write(line) # 빌드 로그를 그대로 출력
                
                match = prototype_error_pattern.search(line)
                if match:
                    function_name = match.group(1)
                    print(f"\n{bcolors.FAIL}프로토타입 오류 감지!{bcolors.ENDC}")
                    print(f"{bcolors.WARNING}  -> 대상 함수: {function_name}{bcolors.ENDC}")
                    
                    # 오류가 발생했으므로 현재 빌드 프로세스 종료
                    process.terminate()
                    process.wait()
                    
                    if find_and_fix_prototype(function_name, "."):
                        fixed_in_this_run = True
                        break # 수정했으므로 내부 루프 탈출하고 빌드 재시도
                    else:
                        print(f"{bcolors.FAIL}치명적 오류: 자동 수정에 실패했습니다. 스크립트를 종료합니다.{bcolors.ENDC}")
                        sys.exit(1)
            
            if fixed_in_this_run:
                attempt += 1
                continue # 다음 빌드 시도

            # 프로세스가 끝날 때까지 대기하고 반환 코드 확인
            return_code = process.wait()
            if return_code == 0:
                print(f"\n{bcolors.OKGREEN}{bcolors.BOLD}빌드에 성공했습니다! 모든 프로토타입 문제가 해결되었습니다.{bcolors.ENDC}")
                break
            else:
                print(f"\n{bcolors.FAIL}빌드가 다른 오류로 인해 실패했습니다 (종료 코드: {return_code}). 스크립트를 종료합니다.{bcolors.ENDC}")
                break

        except FileNotFoundError:
            print(f"{bcolors.FAIL}'make' 명령을 찾을 수 없습니다. PATH 환경변수를 확인해주세요.{bcolors.ENDC}")
            break
        except Exception as e:
            print(f"{bcolors.FAIL}스크립트 실행 중 예외 발생: {e}{bcolors.ENDC}")
            break
            
    if attempt > max_attempts:
        print(f"{bcolors.FAIL}최대 시도 횟수({max_attempts})를 초과했습니다. 해결되지 않은 문제가 있을 수 있습니다.{bcolors.ENDC}")


if __name__ == "__main__":
    run_build()

