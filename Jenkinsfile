pipeline {
    agent any
    // 这里定义环境变量，整个流水线生效
    environment {
        MQTT_BROKER = "192.168.1.100"
        MYSQL_HOST = "192.168.1.200"
        RCS_API_BASE = "http://192.168.1.50:8080"
    }
    stages {
        stage('拉取代码') {
            steps { checkout scm }
        }
        stage('构建镜像') {
            steps {
                sh 'docker build -t rcs-agv-test:${BUILD_NUMBER} .'
            }
        }
        stage('执行自动化测试') {
            steps {
                sh '''
                  mkdir -p report
                  docker run --rm \
                    -e MQTT_BROKER=${MQTT_BROKER} \
                    -e MYSQL_HOST=${MYSQL_HOST} \
                    -e RCS_API_BASE=${RCS_API_BASE} \
                    -v ${WORKSPACE}/report:/app/report \
                    --network host \
                    rcs-agv-test:${BUILD_NUMBER}
                '''
            }
        }
    }
    post {
        always {
            junit allowEmptyResults: true, testResults: 'report/test-result.xml'
            sh "docker rmi rcs-agv-test:${BUILD_NUMBER} || true"
        }
    }
}